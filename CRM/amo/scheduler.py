import asyncio
import logging

from database.db import RepositoryFactory
from services.amo import AmoService
from CRM.amo.AmoCRM import AmoAPIError

logger = logging.getLogger(__name__)


class TokenRefreshScheduler:
    """Планировщик автоматического обновления токенов AmoCRM каждые 12 часов."""

    def __init__(self, check_interval: int = 43200):
        self.check_interval = check_interval
        self.token_repo = RepositoryFactory.get_token_repository()
        self.amo_service = AmoService()
        self._running = False
        self._task = None

    async def start(self):
        if self._running:
            return
        self._running = True
        self._task = asyncio.create_task(self._loop())
        logger.info(f"Планировщик токенов запущен (интервал {self.check_interval}с)")

    async def stop(self):
        if not self._running:
            return
        self._running = False
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None
        logger.info("Планировщик токенов остановлен")

    async def _loop(self):
        while self._running:
            try:
                await self._refresh()
            except Exception as e:
                logger.error(f"Ошибка в планировщике токенов: {e}")
            await asyncio.sleep(self.check_interval)

    async def _refresh(self):
        tokens = self.token_repo.get_tokens()
        if not tokens or not tokens.get('refresh_token'):
            logger.error("Refresh token не найден — требуется повторная авторизация")
            return
        try:
            loop = asyncio.get_event_loop()
            client = await loop.run_in_executor(None, self.amo_service.get_client)
            await client.refresh_connect()
            logger.info("Токены успешно обновлены по расписанию")
        except AmoAPIError as e:
            logger.error(f"Ошибка обновления токена: {e}")
        except Exception as e:
            logger.error(f"Неожиданная ошибка обновления токена: {e}")
