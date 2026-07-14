"""Разрешение настроек: БД (веб-интерфейс) → переменные окружения → дефолты.

Чтение из БД кешируется на короткий TTL, чтобы горячие пути (каждый вебхук)
не ходили в базу за конфигурацией.
"""

import logging
import threading
import time
from typing import Any

from app.core.settings import Settings
from app.db.repositories import ConfigStore

logger = logging.getLogger(__name__)


class DynamicConfig:
    def __init__(self, store: ConfigStore, settings: Settings, cache_ttl: float = 30.0):
        self._store = store
        self._settings = settings
        self._cache_ttl = cache_ttl
        self._cache: dict[str, Any] | None = None
        self._cache_at = 0.0
        self._lock = threading.Lock()

    def get(self, key: str, default: Any = None) -> Any:
        db_config = self._db_config()
        value = db_config.get(key)
        if value not in (None, ""):
            return value
        env_value = getattr(self._settings, key.lower(), None)
        if env_value not in (None, ""):
            return env_value
        return default

    def all_merged(self, keys: list[str]) -> dict[str, Any]:
        return {key: self.get(key) for key in keys}

    def set_fields(self, fields: dict[str, Any]) -> None:
        self._store.update_fields(fields)
        self.invalidate()

    def invalidate(self) -> None:
        with self._lock:
            self._cache = None
            self._cache_at = 0.0

    def _db_config(self) -> dict[str, Any]:
        now = time.monotonic()
        with self._lock:
            if self._cache is not None and now - self._cache_at < self._cache_ttl:
                return self._cache
        try:
            config = self._store.get_config()
        except Exception as e:  # noqa: BLE001 — при недоступной БД работаем от env
            logger.error("Не удалось прочитать конфигурацию из БД: %s", e)
            return self._cache or {}
        with self._lock:
            self._cache = config
            self._cache_at = now
        return config
