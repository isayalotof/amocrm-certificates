"""Асинхронный клиент API Gramotodel: генерация PDF-сертификата по ФИО.

Файл возвращается как bytes и не сохраняется на диск — приложение остаётся
stateless и может масштабироваться репликами без общего тома.
"""

import asyncio
import logging

import httpx

logger = logging.getLogger(__name__)

API_URL = "https://gramotadel.express/api/v1/create/"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36"
)


class GramotodelError(Exception):
    pass


class GramotodelClient:
    def __init__(
        self,
        http: httpx.AsyncClient,
        max_attempts: int = 5,
        initial_delay: float = 2.0,
    ):
        self._http = http
        self._max_attempts = max_attempts
        self._initial_delay = initial_delay

    async def generate_certificate(self, token: str, doc_id: str, full_name: str) -> bytes:
        url = await self._create_document(token, doc_id, full_name)
        logger.info("Сертификат для '%s' создан: %s", full_name, url)
        return await self._download(url)

    async def _create_document(self, token: str, doc_id: str, full_name: str) -> str:
        payload = {
            "secure": token,
            "doc_id": doc_id,
            "mask": [{"%фио": full_name}],
            "result": "link",
        }
        try:
            response = await self._http.post(API_URL, json=payload)
        except httpx.HTTPError as e:
            raise GramotodelError(f"Сетевая ошибка Gramotodel: {e}") from e

        if response.status_code != 200:
            raise GramotodelError(
                f"Ошибка API Gramotodel [{response.status_code}]: {response.text[:300]}"
            )

        body = response.text.strip()
        if body.startswith("http"):
            return body if body.endswith("/pdf") else f"{body}/pdf"

        try:
            result = response.json()
        except ValueError as e:
            raise GramotodelError(f"Неожиданный ответ Gramotodel: {body[:300]}") from e
        if result.get("result") == "success" and result.get("files"):
            return f"https://gramotadel.express/getfile/{result['files'][0]}/pdf"
        raise GramotodelError(f"Неожиданный ответ Gramotodel: {body[:300]}")

    async def _download(self, url: str) -> bytes:
        delay = self._initial_delay
        last_error: Exception | None = None
        for attempt in range(1, self._max_attempts + 1):
            try:
                response = await self._http.get(
                    url, headers={"User-Agent": USER_AGENT}, follow_redirects=True
                )
                if response.status_code == 404 and attempt < self._max_attempts:
                    logger.info("Файл ещё не готов, ожидание %.1fс (попытка %d)", delay, attempt)
                    await asyncio.sleep(delay)
                    delay *= 1.5
                    continue
                if response.status_code != 200:
                    raise GramotodelError(f"Ошибка скачивания: HTTP {response.status_code}")
                if not response.content:
                    raise GramotodelError("Получен пустой файл сертификата")
                logger.info("Сертификат скачан (%d байт)", len(response.content))
                return response.content
            except httpx.HTTPError as e:
                last_error = e
                logger.warning("Сетевая ошибка при скачивании (попытка %d): %s", attempt, e)
                if attempt < self._max_attempts:
                    await asyncio.sleep(delay)
                    delay *= 1.5
        raise GramotodelError(f"Не удалось скачать сертификат: {last_error or 'исчерпаны попытки'}")
