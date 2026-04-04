import logging
import sys
import time

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from routers import auth, pages, settings, webhook

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
)
logger = logging.getLogger(__name__)

app = FastAPI(
    title="AmoCRM Webhook API",
    description="API для обработки вебхуков AmoCRM",
    version="2.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.mount("/static", StaticFiles(directory="static"), name="static")

app.include_router(webhook.router)
app.include_router(settings.router)
app.include_router(auth.router)
app.include_router(pages.router)


@app.middleware("http")
async def log_requests(request: Request, call_next):
    start = time.time()
    response = await call_next(request)
    logger.info(f"{request.method} {request.url.path} {response.status_code} {time.time() - start:.2f}s")
    return response


@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    logger.error(f"Необработанная ошибка: {exc}", exc_info=True)
    return JSONResponse(status_code=500, content={"detail": "Внутренняя ошибка сервера"})


_scheduler = None


@app.on_event("startup")
async def startup():
    global _scheduler
    try:
        from database.db import DatabaseSingleton
        from services.amo import ConfigSyncService
        from CRM.amo.scheduler import TokenRefreshScheduler

        db = DatabaseSingleton.get_instance()
        if not db.is_connected():
            logger.error("Не удалось подключиться к базе данных")
            sys.exit(1)
        logger.info("Подключено к PostgreSQL")

        db.create_tables()
        ConfigSyncService().sync_env_to_database()

        _scheduler = TokenRefreshScheduler()
        await _scheduler.start()
        logger.info("Приложение запущено")
    except Exception as e:
        logger.error(f"Ошибка запуска: {e}", exc_info=True)
        sys.exit(1)


@app.on_event("shutdown")
async def shutdown():
    global _scheduler
    try:
        if _scheduler:
            await _scheduler.stop()
        from database.db import DatabaseSingleton
        db = DatabaseSingleton.get_instance()
        if db.is_connected():
            db.close()
    except Exception as e:
        logger.error(f"Ошибка остановки: {e}")


if __name__ == '__main__':
    import uvicorn
    uvicorn.run(app, host='0.0.0.0', port=8080)
