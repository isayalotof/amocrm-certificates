import asyncio
import logging
import time
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from app.api import auth, pages, webhook
from app.api import settings as settings_api
from app.api.deps import BASE_DIR
from app.container import Container
from app.core.dynamic_config import DynamicConfig
from app.core.logging import setup_logging
from app.core.settings import Settings
from app.db.engine import Database
from app.db.repositories import ConfigStore, OperationLog, TokenStore
from app.integrations.amocrm import AmoCRMClient
from app.integrations.gramotodel import GramotodelClient
from app.services.certificates import CertificateService
from app.services.token_scheduler import TokenRefreshScheduler

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = Settings()
    setup_logging(settings.log_level)

    db = Database(settings.database_url, settings.db_pool_size, settings.db_max_overflow)
    await asyncio.to_thread(db.wait_until_ready)
    await asyncio.to_thread(db.create_tables)
    logger.info("База данных готова")

    tokens = TokenStore(db)
    config_store = ConfigStore(db)
    config = DynamicConfig(config_store, settings, settings.config_cache_ttl_seconds)
    operations = OperationLog(db)

    amo = AmoCRMClient(config, tokens, db, timeout=settings.http_timeout_seconds)
    gramotodel_http = httpx.AsyncClient(timeout=settings.http_timeout_seconds)
    gramotodel = GramotodelClient(gramotodel_http)
    certificates = CertificateService(amo, gramotodel, config, operations)
    scheduler = TokenRefreshScheduler(
        amo, tokens, operations, settings.token_refresh_interval_seconds
    )

    app.state.container = Container(
        settings=settings,
        db=db,
        tokens=tokens,
        config_store=config_store,
        config=config,
        operations=operations,
        amo=amo,
        gramotodel=gramotodel,
        certificates=certificates,
        scheduler=scheduler,
    )

    await scheduler.start()
    logger.info("Приложение запущено")
    try:
        yield
    finally:
        await scheduler.stop()
        await amo.aclose()
        await gramotodel_http.aclose()
        await asyncio.to_thread(db.dispose)
        logger.info("Приложение остановлено")


def create_app() -> FastAPI:
    app = FastAPI(
        title="AmoCRM Certificates",
        description="Интеграция AmoCRM: генерация и прикрепление сертификатов к сделкам",
        version="3.0.0",
        lifespan=lifespan,
    )

    app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")

    app.include_router(webhook.router)
    app.include_router(settings_api.router)
    app.include_router(auth.router)
    app.include_router(pages.router)

    @app.middleware("http")
    async def log_requests(request: Request, call_next):
        start = time.perf_counter()
        response = await call_next(request)
        if request.url.path != "/health":
            logger.info(
                "%s %s %s %.3fs",
                request.method,
                request.url.path,
                response.status_code,
                time.perf_counter() - start,
            )
        return response

    @app.exception_handler(Exception)
    async def global_exception_handler(request: Request, exc: Exception):
        logger.error("Необработанная ошибка на %s: %s", request.url.path, exc, exc_info=True)
        return JSONResponse(status_code=500, content={"detail": "Внутренняя ошибка сервера"})

    return app


app = create_app()
