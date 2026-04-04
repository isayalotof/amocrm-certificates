import os
import time
import logging
from datetime import datetime, timedelta
from typing import Any, Dict, Optional

from sqlalchemy import (Column, DateTime, JSON, MetaData, String, Table,
                        create_engine, delete, insert, select, update)
from sqlalchemy.orm import Session, sessionmaker

logger = logging.getLogger(__name__)

MAX_RECONNECT_ATTEMPTS = 3
RECONNECT_DELAY = 2


class DatabaseSingleton:
    _instance = None

    def __new__(cls, connection_string: Optional[str] = None):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._initialized = False
        return cls._instance

    @classmethod
    def get_instance(cls, connection_string: Optional[str] = None):
        if cls._instance is None:
            return cls(connection_string)
        return cls._instance

    def __init__(self, connection_string: Optional[str] = None):
        if self._initialized:
            return
        self.connection_string = connection_string or os.getenv(
            'DATABASE_URL', 'postgresql://postgres:postgres@postgres:5432/amocrm'
        )
        self.engine = None
        self.SessionLocal = None
        self.metadata = MetaData()
        self._connect()
        self.integration_table = Table(
            'integration_data', self.metadata,
            Column('key', String, primary_key=True),
            Column('value', JSON),
            Column('last_updated', DateTime),
        )
        self._create_tables()
        self._initialized = True

    def _connect(self) -> bool:
        try:
            self.engine = create_engine(
                self.connection_string,
                pool_pre_ping=True,
                pool_recycle=3600,
                connect_args={'connect_timeout': 5},
            )
            self.SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=self.engine)
            with self.engine.connect() as conn:
                conn.execute(select(1))
            logger.info("Connected to PostgreSQL")
            return True
        except Exception as e:
            logger.error(f"Failed to connect to PostgreSQL: {e}")
            return False

    def _create_tables(self) -> bool:
        try:
            self.metadata.create_all(self.engine)
            return True
        except Exception as e:
            logger.error(f"Failed to create tables: {e}")
            return False

    def get_session(self) -> Session:
        return self.SessionLocal()

    def ensure_connection(self) -> bool:
        for attempt in range(MAX_RECONNECT_ATTEMPTS):
            try:
                with self.engine.connect() as conn:
                    conn.execute(select(1))
                return True
            except Exception as e:
                logger.warning(f"PostgreSQL reconnect attempt {attempt + 1}: {e}")
                time.sleep(RECONNECT_DELAY * (attempt + 1))
                self._connect()
        logger.error("Failed to reconnect to PostgreSQL")
        return False

    def is_connected(self) -> bool:
        try:
            with self.engine.connect() as conn:
                conn.execute(select(1))
            return True
        except Exception:
            return False

    def create_tables(self):
        return self._create_tables()

    def close(self):
        if self.engine:
            self.engine.dispose()
            logger.info("Database connection closed")


class Repository:
    def __init__(self):
        self.db = DatabaseSingleton()

    def save(self, key: str, value: Any) -> bool:
        if not key:
            return False
        try:
            if not self.db.ensure_connection():
                return False
            now = datetime.now()
            with self.db.get_session() as session:
                exists = session.execute(
                    select(self.db.integration_table).where(self.db.integration_table.c.key == key)
                ).fetchone()
                if exists:
                    session.execute(
                        update(self.db.integration_table)
                        .where(self.db.integration_table.c.key == key)
                        .values(value=value, last_updated=now)
                    )
                else:
                    session.execute(
                        insert(self.db.integration_table).values(key=key, value=value, last_updated=now)
                    )
                session.commit()
            return True
        except Exception as e:
            logger.error(f"Repository.save({key}): {e}")
            return False

    def get(self, key: str) -> Optional[Any]:
        try:
            if not self.db.ensure_connection():
                return None
            with self.db.get_session() as session:
                row = session.execute(
                    select(self.db.integration_table).where(self.db.integration_table.c.key == key)
                ).fetchone()
                return row.value if row else None
        except Exception as e:
            logger.error(f"Repository.get({key}): {e}")
            return None

    def delete(self, key: str) -> bool:
        try:
            if not self.db.ensure_connection():
                return False
            with self.db.get_session() as session:
                session.execute(
                    delete(self.db.integration_table).where(self.db.integration_table.c.key == key)
                )
                session.commit()
            return True
        except Exception as e:
            logger.error(f"Repository.delete({key}): {e}")
            return False

    def get_all(self) -> Dict[str, Any]:
        try:
            if not self.db.ensure_connection():
                return {}
            with self.db.get_session() as session:
                rows = session.execute(select(self.db.integration_table)).fetchall()
                return {row.key: row.value for row in rows}
        except Exception as e:
            logger.error(f"Repository.get_all: {e}")
            return {}


class TokenRepository(Repository):
    tokens_key = 'tokens'

    def save_tokens(self, access_token: str, refresh_token: str) -> bool:
        if not access_token or not refresh_token:
            return False
        return self.save(self.tokens_key, {
            'access_token': access_token,
            'refresh_token': refresh_token,
            'expires_at': (datetime.now() + timedelta(days=30)).isoformat(),
            'last_updated': datetime.now().isoformat(),
        })

    def get_tokens(self) -> Optional[Dict[str, Any]]:
        tokens = self.get(self.tokens_key)
        if not tokens:
            return None
        try:
            expires_at = datetime.fromisoformat(tokens.get('expires_at', '2000-01-01'))
            tokens['expired'] = expires_at <= datetime.now()
            tokens['expires_in_hours'] = round((expires_at - datetime.now()).total_seconds() / 3600, 2)
        except Exception as e:
            logger.error(f"Token expiry check: {e}")
            tokens['expired'] = None
            tokens['expires_in_hours'] = None
        return tokens

    def delete_tokens(self) -> bool:
        return self.delete(self.tokens_key)


class ConfigRepository(Repository):
    config_key = 'amo_config'

    def save_config(self, config: Dict[str, Any]) -> bool:
        if not config:
            return False
        return self.save(self.config_key, config)

    def get_config(self) -> Optional[Dict[str, Any]]:
        return self.get(self.config_key)

    def update_config_field(self, key: str, value: Any) -> bool:
        cfg = self.get_config() or {}
        cfg[key] = value
        return self.save_config(cfg)

    def get_config_field(self, key: str, default: Any = None) -> Any:
        cfg = self.get_config() or {}
        return cfg.get(key, default)


class ErrorRepository(Repository):
    error_key = 'last_error'

    def save_error(self, message: str) -> bool:
        return self.save(self.error_key, {
            'timestamp': datetime.now().isoformat(),
            'message': message,
        })

    def get_last_error(self) -> Optional[Dict[str, Any]]:
        return self.get(self.error_key)


class RepositoryFactory:
    @staticmethod
    def get_token_repository() -> TokenRepository:
        return TokenRepository()

    @staticmethod
    def get_config_repository() -> ConfigRepository:
        return ConfigRepository()

    @staticmethod
    def get_error_repository() -> ErrorRepository:
        return ErrorRepository()

    @staticmethod
    def get_repository() -> Repository:
        return Repository()
