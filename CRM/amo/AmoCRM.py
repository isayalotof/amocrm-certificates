import json
import logging
import asyncio
from datetime import datetime, timedelta
from functools import wraps
from typing import Any, Dict, Optional

import requests

from database.db import RepositoryFactory

logger = logging.getLogger(__name__)


class AmoAPIError(Exception):
    pass


def refresh_token_decorator(func):
    @wraps(func)
    def wrapper(self, *args, **kwargs):
        try:
            if not self.access_token:
                stored = self.token_repo.get_tokens()
                if stored and stored.get('access_token'):
                    self.access_token = stored['access_token']
                    self.refresh_token = stored['refresh_token']
                    self._token_expires_at = stored.get('expires_at')
                else:
                    raise AmoAPIError("Токен доступа недоступен")
            result = func(self, *args, **kwargs)
            if isinstance(result, dict) and result.get('status_code') == 401:
                logger.info("Статус 401 — обновляем токен")
                asyncio.run(self.refresh_connect())
                return func(self, *args, **kwargs)
            return result
        except requests.exceptions.RequestException as e:
            if e.response and e.response.status_code == 401:
                try:
                    asyncio.run(self.refresh_connect())
                    return func(self, *args, **kwargs)
                except Exception as re:
                    raise AmoAPIError(f"Не удалось обновить токен: {re}")
            raise AmoAPIError(f"Ошибка запроса: {e}")
        except AmoAPIError as e:
            if "HTTP Ошибка 401" in str(e):
                try:
                    asyncio.run(self.refresh_connect())
                    return func(self, *args, **kwargs)
                except Exception as re:
                    raise AmoAPIError(f"Не удалось обновить токен: {re}")
            raise
        except Exception as e:
            raise AmoAPIError(f"Ошибка в {func.__name__}: {e}")
    return wrapper


class AmoClient:
    _instance = None
    _initialized = False
    _token_lock = asyncio.Lock()

    def __new__(cls, authorization_code: Optional[str] = None):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._initialized = False
        return cls._instance

    def __init__(self, authorization_code: Optional[str] = None):
        if self._initialized:
            if authorization_code and authorization_code != self.authorization_code:
                self.update_authorization_code(authorization_code)
            return

        self.token_repo = RepositoryFactory.get_token_repository()
        self.config_repo = RepositoryFactory.get_config_repository()
        self.error_repo = RepositoryFactory.get_error_repository()

        self._load_config_from_db()

        if not hasattr(self, 'client_id') or not self.client_id:
            self._load_config_from_env(authorization_code)
            self._save_config_to_db()

        self.base_url = f"https://{self.subdomain}.amocrm.ru"
        self.access_link = f"{self.base_url}/oauth2/access_token"
        self.files_service_url = None

        self.access_token = None
        self.refresh_token = None
        self._token_expires_at = None

        tokens = self.token_repo.get_tokens()
        if tokens:
            self.access_token = tokens.get('access_token')
            self.refresh_token = tokens.get('refresh_token')
            self._token_expires_at = tokens.get('expires_at')
            logger.info("Токены загружены из хранилища")

        if not self.access_token and self.authorization_code:
            try:
                self._get_tokens_by_authorization_code()
                if self.access_token and self.refresh_token:
                    self.token_repo.save_tokens(self.access_token, self.refresh_token)
            except Exception as e:
                logger.error(f"Не удалось получить первый токен: {e}")
                raise

        self._initialized = True

    def _load_config_from_db(self):
        stored = self.config_repo.get_config()
        if stored:
            logger.info("Настройки AmoCRM загружены из БД")
            for key in ['client_id', 'client_secret', 'authorization_code', 'redirect_url',
                        'subdomain', 'fio_field_id', 'integration_name', 'gramotodel_token',
                        'doc_id', 'file_field_id']:
                setattr(self, key, stored.get(key))

    def _load_config_from_env(self, authorization_code: Optional[str] = None):
        from config.config import config as cfg
        logger.info("Загрузка настроек AmoCRM из переменных окружения")
        self.client_id = cfg.get('client_id')
        self.client_secret = cfg.get('client_secret')
        self.authorization_code = authorization_code or cfg.get('authorization_code')
        self.redirect_url = cfg.get('redirect_url')
        self.subdomain = cfg.get('subdomain')
        self.fio_field_id = cfg.get('fio_field_id')
        self.integration_name = cfg.get('integration_name')
        self.file_field_id = cfg.get('file_field_id')
        self.gramotodel_token = cfg.get('gramotodel_token')
        self.doc_id = cfg.get('doc_id')

    def _save_config_to_db(self) -> bool:
        data = {k: getattr(self, k, None) for k in [
            'client_id', 'client_secret', 'authorization_code', 'redirect_url',
            'subdomain', 'fio_field_id', 'integration_name', 'file_field_id',
            'gramotodel_token', 'doc_id',
        ]}
        try:
            result = self.config_repo.save_config(data)
            if result:
                logger.info("Настройки AmoCRM сохранены в БД")
            return result
        except Exception as e:
            logger.error(f"Ошибка сохранения настроек в БД: {e}")
            return False

    def update_authorization_code(self, new_code: str) -> bool:
        self.authorization_code = new_code
        self.config_repo.update_config_field('authorization_code', new_code)
        try:
            self._get_tokens_by_authorization_code()
            if self.access_token and self.refresh_token:
                self.token_repo.save_tokens(self.access_token, self.refresh_token)
                logger.info("Новые токены получены и сохранены")
                return True
        except Exception as e:
            logger.error(f"Ошибка получения токенов с новым кодом: {e}")
        return False

    def _get_tokens_by_authorization_code(self) -> None:
        data = {
            'client_id': self.client_id,
            'client_secret': self.client_secret,
            'grant_type': 'authorization_code',
            'code': self.authorization_code,
            'redirect_uri': self.redirect_url,
        }
        logger.info(f"Запрос токенов по auth code: {self.authorization_code[:10]}...")
        response = requests.post(self.access_link, headers={'Content-Type': 'application/json'}, json=data)
        result = self._handle_response(response)
        if not result.get('access_token') or not result.get('refresh_token'):
            raise AmoAPIError("Некорректный ответ с токенами от AmoCRM")
        self.access_token = result['access_token']
        self.refresh_token = result['refresh_token']
        self.token_repo.save_tokens(self.access_token, self.refresh_token)
        logger.info("Токены получены и сохранены")

    async def refresh_connect(self) -> None:
        logger.info("Обновление токенов")
        async with self._token_lock:
            if not self.refresh_token:
                raise AmoAPIError("Refresh token отсутствует")
            data = {
                'client_id': self.client_id,
                'client_secret': self.client_secret,
                'grant_type': 'refresh_token',
                'refresh_token': self.refresh_token,
                'redirect_uri': self.redirect_url,
            }
            try:
                response = requests.post(
                    self.access_link, headers={'Content-Type': 'application/json'},
                    json=data, timeout=30,
                )
                if response.status_code != 200:
                    self.token_repo.delete_tokens()
                    self.access_token = None
                    self.refresh_token = None
                    raise AmoAPIError(f"Не удалось обновить токены: HTTP {response.status_code}")
                result = response.json()
                if not result.get('access_token') or not result.get('refresh_token'):
                    raise AmoAPIError("Некорректный ответ с токенами при обновлении")
                self.access_token = result['access_token']
                self.refresh_token = result['refresh_token']
                self._token_expires_at = (datetime.now() + timedelta(days=30)).isoformat()
                self.token_repo.save(self.token_repo.tokens_key, {
                    'access_token': self.access_token,
                    'refresh_token': self.refresh_token,
                    'expires_at': self._token_expires_at,
                    'last_updated': datetime.now().isoformat(),
                })
                logger.info("Токены успешно обновлены")
            except AmoAPIError:
                raise
            except Exception as e:
                self.token_repo.delete_tokens()
                self.access_token = None
                self.refresh_token = None
                raise AmoAPIError(f"Ошибка обновления токенов: {e}")

    @refresh_token_decorator
    def _make_request(self, method: str, url: str, headers: Optional[Dict] = None, **kwargs) -> Dict[str, Any]:
        if not self.access_token:
            raise AmoAPIError("Токен доступа недоступен")
        if headers is None:
            headers = {}
        headers['Authorization'] = f'Bearer {self.access_token}'
        logger.debug(f"{method} {url}")
        try:
            response = requests.request(method, url, headers=headers, **kwargs)
            return self._handle_response(response)
        except requests.exceptions.RequestException as e:
            raise AmoAPIError(f"Ошибка запроса: {e}")

    def get_lead_info(self, lead_id: str) -> Dict[str, Any]:
        logger.info(f"Получение информации о сделке {lead_id}")
        return self._make_request('GET', f"{self.base_url}/api/v4/leads/{lead_id}")

    def recording_value_in_field(self, lead_id: str, field_id: str, value: str) -> bool:
        data = {
            "id": lead_id,
            "custom_fields_values": [{"field_id": field_id, "values": [{"value": value}]}],
        }
        self._make_request('PATCH', f"{self.base_url}/api/v4/leads/{lead_id}", json=data)
        return True

    def _get_files_service_url(self) -> str:
        if not self.files_service_url:
            response = self._make_request('GET', f'{self.base_url}/api/v4/account?with=drive_url')
            self.files_service_url = response.get('drive_url', 'https://drive-b.amocrm.ru')
        return self.files_service_url

    def create_upload_session(self, file_name: str, file_size: str, mime_type: str = 'pdf',
                              file_uuid: Optional[str] = None) -> Dict[str, Any]:
        files_url = self._get_files_service_url()
        data = {
            "file_name": file_name,
            "file_size": int(file_size),
            "content_type": mime_type if '/' in mime_type else f"application/{mime_type}",
        }
        if file_uuid:
            data["file_uuid"] = file_uuid
        return self._make_request('POST', f'{files_url}/v1.0/sessions', json=data)

    def upload_file_part(self, session_token: str, file_path: str, part_number: int,
                         part_size: int) -> Dict[str, Any]:
        try:
            with open(file_path, 'rb') as f:
                f.seek(part_number * part_size)
                part = f.read(part_size)
                response = self._make_request(
                    'POST', session_token,
                    headers={'Content-Type': 'application/octet-stream'}, data=part,
                )
                if 'next_url' in response:
                    next_part = self.upload_file_part(response['next_url'], file_path, part_number + 1, part_size)
                    if 'uuid' in next_part:
                        return next_part
                return response
        except IOError as e:
            raise AmoAPIError(f"Не удалось прочитать файл: {e}")

    def attach_file_to_deal(self, deal_id: str, file_uuid: str) -> Dict[str, Any]:
        return self._make_request(
            'PUT', f'{self.base_url}/api/v4/leads/{deal_id}/files',
            json=[{"file_uuid": file_uuid}],
        )

    def attach_file_to_field(self, entity_id: str, field_id: int, file_uuid: str,
                             version_uuid: str, file_name: str, file_size: int,
                             entity_type: str = 'leads') -> Dict[str, Any]:
        data = {"custom_fields_values": [{"field_id": field_id, "values": [{"value": {
            "file_uuid": file_uuid, "version_uuid": version_uuid,
            "file_name": file_name, "file_size": file_size,
        }}]}]}
        return self._make_request('PATCH', f"{self.base_url}/api/v4/{entity_type}/{entity_id}", json=data)

    def _handle_response(self, response: requests.Response) -> Dict[str, Any]:
        try:
            result = {"status_code": response.status_code}
            try:
                json_response = response.json() if response.text else {}
                result.update(json_response)
            except json.JSONDecodeError as e:
                logger.error(f"Ошибка декодирования JSON: {e}")
                result.update({"error": "Некорректный JSON", "text": response.text})
            if response.status_code >= 400:
                error_msg = result.get("detail") or result.get("error") or result.get("title") or "Неизвестная ошибка"
                raise AmoAPIError(f"HTTP Ошибка {response.status_code}: {error_msg}")
            return result
        except AmoAPIError:
            raise
        except Exception as e:
            raise AmoAPIError(f"Неожиданная ошибка: {e}")

    def get_fio_by_field_id(self, lead_info: Dict, field_id=None) -> Optional[str]:
        if not isinstance(lead_info, dict) or not lead_info.get('custom_fields_values'):
            return None
        if field_id is None:
            field_id = self.fio_field_id
        field_id_int = int(field_id) if isinstance(field_id, str) and field_id.isdigit() else (
            field_id if isinstance(field_id, int) else None
        )
        for field in lead_info.get('custom_fields_values', []):
            current = field.get('field_id')
            if current == field_id or (field_id_int is not None and current == field_id_int):
                values = field.get('values')
                if values:
                    return values[0].get('value')
        logger.warning(f"Поле с ID {field_id} не найдено")
        return None


class AmoClientFactory:
    @staticmethod
    def get_client(authorization_code: Optional[str] = None) -> AmoClient:
        return AmoClient(authorization_code)
