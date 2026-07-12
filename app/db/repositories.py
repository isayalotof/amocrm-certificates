import logging
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select

from app.db.engine import Database
from app.db.models import KVEntry, Operation

logger = logging.getLogger(__name__)

TOKENS_KEY = "tokens"
CONFIG_KEY = "amo_config"


class KVStore:
    """Простое key-value хранилище поверх таблицы integration_data."""

    def __init__(self, db: Database):
        self._db = db

    def get(self, key: str) -> Any | None:
        with self._db.session() as session:
            entry = session.get(KVEntry, key)
            return entry.value if entry else None

    def set(self, key: str, value: Any) -> None:
        with self._db.session() as session:
            session.merge(KVEntry(key=key, value=value, last_updated=datetime.utcnow()))

    def delete(self, key: str) -> None:
        with self._db.session() as session:
            entry = session.get(KVEntry, key)
            if entry:
                session.delete(entry)


class TokenStore(KVStore):
    """Хранилище OAuth-токенов AmoCRM. Общее для всех воркеров и реплик."""

    def save_tokens(self, access_token: str, refresh_token: str) -> None:
        if not access_token or not refresh_token:
            raise ValueError("Токены не могут быть пустыми")
        self.set(
            TOKENS_KEY,
            {
                "access_token": access_token,
                "refresh_token": refresh_token,
                "expires_at": (datetime.utcnow() + timedelta(days=30)).isoformat(),
                "last_updated": datetime.utcnow().isoformat(),
            },
        )

    def get_tokens(self) -> dict[str, Any] | None:
        return self.get(TOKENS_KEY)

    def delete_tokens(self) -> None:
        self.delete(TOKENS_KEY)


class ConfigStore(KVStore):
    """Динамическая конфигурация, редактируемая через веб-интерфейс."""

    def get_config(self) -> dict[str, Any]:
        return self.get(CONFIG_KEY) or {}

    def save_config(self, config: dict[str, Any]) -> None:
        self.set(CONFIG_KEY, config)

    def update_fields(self, fields: dict[str, Any]) -> None:
        config = self.get_config()
        config.update(fields)
        self.save_config(config)


class OperationLog:
    """Журнал операций для дашборда и диагностики."""

    def __init__(self, db: Database):
        self._db = db

    def add(
        self, type_: str, status: str, lead_id: str | None = None, detail: str | None = None
    ) -> None:
        try:
            with self._db.session() as session:
                session.add(
                    Operation(
                        created_at=datetime.utcnow(),
                        type=type_,
                        status=status,
                        lead_id=lead_id,
                        detail=(detail or "")[:2000] or None,
                    )
                )
        except Exception as e:  # noqa: BLE001 — журнал не должен ронять основную операцию
            logger.error("Не удалось записать операцию в журнал: %s", e)

    def recent(self, limit: int = 20) -> list[Operation]:
        with self._db.session() as session:
            rows = session.execute(
                select(Operation).order_by(Operation.created_at.desc()).limit(limit)
            ).scalars()
            return list(rows)
