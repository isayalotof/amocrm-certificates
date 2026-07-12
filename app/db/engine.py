import logging
import time
from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.models import Base

logger = logging.getLogger(__name__)


class Database:
    """Управление подключением к БД. Создаётся один раз на процесс в lifespan.

    Никаких синглтонов: экземпляр передаётся явно через app.state.
    """

    def __init__(self, url: str, pool_size: int = 5, max_overflow: int = 10):
        self.url = url
        if url.startswith("sqlite"):
            # Для тестов: одна in-memory база на все соединения
            self.engine = create_engine(
                url,
                connect_args={"check_same_thread": False},
                poolclass=StaticPool,
            )
        else:
            self.engine = create_engine(
                url,
                pool_pre_ping=True,
                pool_recycle=3600,
                pool_size=pool_size,
                max_overflow=max_overflow,
                connect_args={"connect_timeout": 5},
            )
        self._session_factory = sessionmaker(
            bind=self.engine, autocommit=False, autoflush=False, expire_on_commit=False
        )

    @property
    def is_postgres(self) -> bool:
        return self.engine.dialect.name == "postgresql"

    def wait_until_ready(self, attempts: int = 10, delay: float = 2.0) -> None:
        """Ждёт готовности БД при старте (полезно при одновременном запуске контейнеров)."""
        last_error: Exception | None = None
        for attempt in range(1, attempts + 1):
            try:
                with self.engine.connect() as conn:
                    conn.execute(select(1))
                return
            except Exception as e:  # noqa: BLE001
                last_error = e
                logger.warning("БД недоступна (попытка %d/%d): %s", attempt, attempts, e)
                time.sleep(delay)
        raise RuntimeError(f"База данных недоступна: {last_error}")

    def create_tables(self) -> None:
        Base.metadata.create_all(self.engine)

    def ping(self) -> bool:
        try:
            with self.engine.connect() as conn:
                conn.execute(select(1))
            return True
        except Exception:  # noqa: BLE001
            return False

    @contextmanager
    def session(self) -> Iterator[Session]:
        session = self._session_factory()
        try:
            yield session
            session.commit()
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()

    def dispose(self) -> None:
        self.engine.dispose()
