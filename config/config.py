import os
import sys
import logging
from dotenv import load_dotenv

load_dotenv()
logger = logging.getLogger(__name__)

_REQUIRED_ENV = ['client_id', 'client_secret', 'subdomain', 'redirect_url',
                 'gramotodel_token', 'doc_id', 'fio_field_id']
_SECURITY_REQUIRED = ['SECRET_KEY', 'ADMIN_PASSWORD']

_DEFAULTS = {
    'fio_field_id': '780443',
    'ADMIN_USERNAME': 'admin',
    'integration_name': 'Сертификаты',
}


class ConfigManager:
    """Единственная точка доступа к конфигурации приложения.

    Приоритет: БД → переменные окружения → дефолты.
    """

    def __init__(self):
        self._repo = None  # lazy init, чтобы не было циклических импортов

    @property
    def _config_repo(self):
        if self._repo is None:
            from database.db import RepositoryFactory
            self._repo = RepositoryFactory.get_config_repository()
        return self._repo

    def get(self, key: str, default=None):
        try:
            value = self._config_repo.get_config_field(key)
            if value is not None:
                return value
        except Exception:
            pass
        env_value = os.getenv(key)
        if env_value is not None:
            return env_value
        return _DEFAULTS.get(key, default)

    def set(self, key: str, value) -> bool:
        try:
            return self._config_repo.update_config_field(key, value)
        except Exception as e:
            logger.error(f"ConfigManager.set({key}): {e}")
            return False

    def get_all(self) -> dict:
        try:
            return self._config_repo.get_config() or {}
        except Exception:
            return {}

    def validate_startup(self):
        """Падает с sys.exit(1) если не заданы обязательные переменные."""
        missing = [v for v in _REQUIRED_ENV if not self.get(v)]
        missing += [v for v in _SECURITY_REQUIRED if not os.getenv(v)]
        if missing:
            logger.error("Отсутствуют обязательные переменные окружения: %s", missing)
            sys.exit(1)


config = ConfigManager()
