"""Асинхронный клиент AmoCRM.

Особенности, важные для горизонтального масштабирования:

- Все HTTP-вызовы асинхронные (httpx), event loop не блокируется.
- Токены хранятся в БД и разделяются всеми воркерами и репликами.
- Refresh-токен AmoCRM одноразовый, поэтому обновление защищено сразу двумя
  замками: asyncio.Lock внутри процесса и pg_advisory_xact_lock между
  процессами/репликами. После захвата замка токены перечитываются из БД —
  если их уже обновил другой воркер, повторный refresh не выполняется.
"""

import asyncio
import logging
from datetime import datetime, timedelta
from typing import Any

import httpx
from sqlalchemy import insert, select, text, update

from app.core.dynamic_config import DynamicConfig
from app.db.engine import Database
from app.db.models import KVEntry
from app.db.repositories import TOKENS_KEY, TokenStore

logger = logging.getLogger(__name__)

# Произвольная константа-ключ межпроцессного замка обновления токенов
_PG_TOKEN_LOCK_KEY = 0x616D6F01


class AmoAPIError(Exception):
    pass


class AmoNotAuthorizedError(AmoAPIError):
    pass


class AmoCRMClient:
    def __init__(
        self,
        config: DynamicConfig,
        tokens: TokenStore,
        db: Database,
        timeout: float = 30.0,
    ):
        self._config = config
        self._tokens = tokens
        self._db = db
        self._timeout = timeout
        self._http = httpx.AsyncClient(timeout=timeout)
        self._refresh_lock = asyncio.Lock()
        self._drive_url: str | None = None

    async def aclose(self) -> None:
        await self._http.aclose()

    @property
    def base_url(self) -> str:
        subdomain = self._config.get("subdomain")
        if not subdomain:
            raise AmoNotAuthorizedError("Не задан subdomain AmoCRM")
        return f"https://{subdomain}.amocrm.ru"

    # ------------------------------------------------------------------ OAuth

    async def exchange_authorization_code(self, code: str) -> None:
        """Обменивает authorization code на пару токенов и сохраняет её в БД."""
        payload = self._oauth_payload("authorization_code", code=code)
        response = await self._http.post(f"{self.base_url}/oauth2/access_token", json=payload)
        data = self._parse_json(response)
        if response.status_code != 200 or not data.get("access_token"):
            raise AmoAPIError(
                f"Не удалось обменять код авторизации: HTTP {response.status_code}: "
                f"{data.get('hint') or data.get('detail') or response.text[:300]}"
            )
        await asyncio.to_thread(
            self._tokens.save_tokens, data["access_token"], data["refresh_token"]
        )
        self._config.set_fields({"authorization_code": code})
        logger.info("Токены получены по коду авторизации и сохранены")

    async def refresh_tokens(self) -> str:
        """Обновляет токены; безопасно при конкурентных вызовах из многих воркеров.

        Возвращает актуальный access_token.
        """
        stale = await asyncio.to_thread(self._tokens.get_tokens)
        stale_access = (stale or {}).get("access_token")
        async with self._refresh_lock:
            return await asyncio.to_thread(self._refresh_sync, stale_access)

    def _refresh_sync(self, stale_access_token: str | None) -> str:
        table = KVEntry.__table__
        with self._db.engine.begin() as conn:
            if self._db.is_postgres:
                conn.execute(
                    text("SELECT pg_advisory_xact_lock(:key)"), {"key": _PG_TOKEN_LOCK_KEY}
                )
            row = conn.execute(
                select(table.c.value).where(table.c.key == TOKENS_KEY)
            ).fetchone()
            current = row.value if row else None

            # Другой воркер уже обновил токены, пока мы ждали замок
            current_access = (current or {}).get("access_token")
            if current_access and current_access != stale_access_token:
                logger.info("Токены уже обновлены другим воркером")
                return current_access

            refresh_token = (current or {}).get("refresh_token")
            if not refresh_token:
                raise AmoNotAuthorizedError(
                    "Refresh token отсутствует — нужна повторная авторизация"
                )

            payload = self._oauth_payload("refresh_token", refresh_token=refresh_token)
            with httpx.Client(timeout=self._timeout) as http:
                response = http.post(f"{self.base_url}/oauth2/access_token", json=payload)
            data = self._parse_json(response)
            if response.status_code != 200 or not data.get("access_token"):
                raise AmoAPIError(
                    f"Не удалось обновить токены: HTTP {response.status_code}: "
                    f"{data.get('hint') or response.text[:300]}"
                )

            new_value = {
                "access_token": data["access_token"],
                "refresh_token": data["refresh_token"],
                "expires_at": (datetime.utcnow() + timedelta(days=30)).isoformat(),
                "last_updated": datetime.utcnow().isoformat(),
            }
            if row:
                conn.execute(
                    update(table)
                    .where(table.c.key == TOKENS_KEY)
                    .values(value=new_value, last_updated=datetime.utcnow())
                )
            else:
                conn.execute(
                    insert(table).values(
                        key=TOKENS_KEY, value=new_value, last_updated=datetime.utcnow()
                    )
                )
            logger.info("Токены AmoCRM обновлены")
            return data["access_token"]

    def _oauth_payload(self, grant_type: str, **extra: str) -> dict[str, str]:
        payload = {
            "client_id": self._config.get("client_id"),
            "client_secret": self._config.get("client_secret"),
            "redirect_uri": self._config.get("redirect_url"),
            "grant_type": grant_type,
        }
        if grant_type == "authorization_code":
            payload["code"] = extra["code"]
        else:
            payload["refresh_token"] = extra["refresh_token"]
        return payload

    async def _access_token(self) -> str:
        tokens = await asyncio.to_thread(self._tokens.get_tokens)
        access = (tokens or {}).get("access_token")
        if not access:
            raise AmoNotAuthorizedError("Нет access token — интеграция не авторизована")
        return access

    # -------------------------------------------------------------- Запросы

    async def _request(self, method: str, url: str, **kwargs: Any) -> dict[str, Any]:
        token = await self._access_token()
        response = await self._authorized_request(method, url, token, **kwargs)
        if response.status_code == 401:
            logger.info("HTTP 401 от AmoCRM — обновляем токен и повторяем запрос")
            token = await self.refresh_tokens()
            response = await self._authorized_request(method, url, token, **kwargs)
        data = self._parse_json(response)
        if response.status_code >= 400:
            message = data.get("detail") or data.get("title") or response.text[:300]
            raise AmoAPIError(f"HTTP {response.status_code}: {message}")
        return data

    async def _authorized_request(
        self, method: str, url: str, token: str, **kwargs: Any
    ) -> httpx.Response:
        headers = dict(kwargs.pop("headers", None) or {})
        headers["Authorization"] = f"Bearer {token}"
        try:
            return await self._http.request(method, url, headers=headers, **kwargs)
        except httpx.HTTPError as e:
            raise AmoAPIError(f"Сетевая ошибка запроса к AmoCRM: {e}") from e

    @staticmethod
    def _parse_json(response: httpx.Response) -> dict[str, Any]:
        try:
            data = response.json() if response.text else {}
            return data if isinstance(data, dict) else {"data": data}
        except ValueError:
            return {}

    # ------------------------------------------------------------------- API

    async def get_account(self) -> dict[str, Any]:
        return await self._request("GET", f"{self.base_url}/api/v4/account")

    async def get_lead(self, lead_id: str) -> dict[str, Any]:
        return await self._request("GET", f"{self.base_url}/api/v4/leads/{lead_id}")

    async def _get_drive_url(self) -> str:
        if not self._drive_url:
            account = await self._request(
                "GET", f"{self.base_url}/api/v4/account?with=drive_url"
            )
            self._drive_url = account.get("drive_url") or "https://drive-b.amocrm.ru"
        return self._drive_url

    async def upload_file(
        self, file_name: str, content: bytes, mime_type: str = "application/pdf"
    ) -> dict[str, Any]:
        """Загружает файл в файловый сервис AmoCRM, возвращает {uuid, version_uuid, ...}."""
        drive_url = await self._get_drive_url()
        session = await self._request(
            "POST",
            f"{drive_url}/v1.0/sessions",
            json={
                "file_name": file_name,
                "file_size": len(content),
                "content_type": mime_type,
            },
        )
        upload_url = session.get("upload_url")
        if not upload_url:
            raise AmoAPIError(f"Не удалось создать сессию загрузки: {session}")

        part_size = int(session.get("max_part_size") or 131072)
        offset = 0
        response: dict[str, Any] = {}
        while offset < len(content):
            part = content[offset : offset + part_size]
            response = await self._request(
                "POST",
                upload_url,
                headers={"Content-Type": "application/octet-stream"},
                content=part,
            )
            offset += part_size
            next_url = response.get("next_url")
            if not next_url:
                break
            upload_url = next_url

        if "uuid" not in response:
            raise AmoAPIError(f"Загрузка файла не завершилась выдачей uuid: {response}")
        return response

    async def attach_file_to_lead(self, lead_id: str, file_uuid: str) -> dict[str, Any]:
        return await self._request(
            "PUT",
            f"{self.base_url}/api/v4/leads/{lead_id}/files",
            json=[{"file_uuid": file_uuid}],
        )

    async def attach_file_to_field(
        self,
        lead_id: str,
        field_id: int,
        file_uuid: str,
        version_uuid: str,
        file_name: str,
        file_size: int,
    ) -> dict[str, Any]:
        data = {
            "custom_fields_values": [
                {
                    "field_id": field_id,
                    "values": [
                        {
                            "value": {
                                "file_uuid": file_uuid,
                                "version_uuid": version_uuid,
                                "file_name": file_name,
                                "file_size": file_size,
                            }
                        }
                    ],
                }
            ]
        }
        return await self._request(
            "PATCH", f"{self.base_url}/api/v4/leads/{lead_id}", json=data
        )

    @staticmethod
    def extract_field_value(lead: dict[str, Any], field_id: Any) -> str | None:
        """Достаёт значение кастомного поля сделки по его ID (строка или число)."""
        fields = lead.get("custom_fields_values") if isinstance(lead, dict) else None
        if not fields:
            return None
        field_id_int: int | None = None
        if isinstance(field_id, int):
            field_id_int = field_id
        elif isinstance(field_id, str) and field_id.isdigit():
            field_id_int = int(field_id)
        for field in fields:
            current = field.get("field_id")
            if current == field_id or (field_id_int is not None and current == field_id_int):
                values = field.get("values") or []
                if values:
                    return values[0].get("value")
        return None
