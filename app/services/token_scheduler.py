"""Периодическое обновление токенов AmoCRM.

Работает в каждом воркере, но гонки исключены: AmoCRMClient.refresh_tokens
использует advisory lock PostgreSQL и после захвата замка проверяет, не
обновил ли токены другой процесс. Стартовая задержка с джиттером разводит
воркеры по времени.
"""

import asyncio
import logging
import random

from app.db.repositories import OperationLog, TokenStore
from app.integrations.amocrm import AmoCRMClient, AmoNotAuthorizedError

logger = logging.getLogger(__name__)

OP_TOKEN_REFRESH = "Обновление токена"


class TokenRefreshScheduler:
    def __init__(
        self,
        amo: AmoCRMClient,
        tokens: TokenStore,
        operations: OperationLog,
        interval_seconds: int = 12 * 3600,
    ):
        self._amo = amo
        self._tokens = tokens
        self._operations = operations
        self._interval = interval_seconds
        self._task: asyncio.Task | None = None

    async def start(self) -> None:
        if self._task:
            return
        self._task = asyncio.create_task(self._loop(), name="token-refresh")
        logger.info("Планировщик обновления токенов запущен (интервал %dс)", self._interval)

    async def stop(self) -> None:
        if not self._task:
            return
        self._task.cancel()
        try:
            await self._task
        except asyncio.CancelledError:
            pass
        self._task = None
        logger.info("Планировщик обновления токенов остановлен")

    async def _loop(self) -> None:
        # Джиттер, чтобы воркеры не обновляли токен одновременно
        await asyncio.sleep(random.uniform(5, 60))
        while True:
            await self._refresh_once()
            await asyncio.sleep(self._interval)

    async def _refresh_once(self) -> None:
        try:
            tokens = await asyncio.to_thread(self._tokens.get_tokens)
            if not tokens or not tokens.get("refresh_token"):
                logger.warning("Refresh token не найден — нужна авторизация через веб-интерфейс")
                return
            await self._amo.refresh_tokens()
            await asyncio.to_thread(
                self._operations.add, OP_TOKEN_REFRESH, "success", None, "Обновлено по расписанию"
            )
        except AmoNotAuthorizedError as e:
            logger.warning("Обновление токена невозможно: %s", e)
        except asyncio.CancelledError:
            raise
        except Exception as e:  # noqa: BLE001 — цикл должен пережить любую ошибку
            logger.error("Ошибка планового обновления токена: %s", e)
            await asyncio.to_thread(
                self._operations.add, OP_TOKEN_REFRESH, "error", None, str(e)
            )
