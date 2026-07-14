import logging

from fastapi import APIRouter, BackgroundTasks, Request
from fastapi.responses import JSONResponse

from app.api.deps import ContainerDep
from app.services.webhook_parser import extract_lead_id

logger = logging.getLogger(__name__)
router = APIRouter(tags=["webhook"])

# Путь сохранён для совместимости с уже настроенными интеграциями AmoCRM
WEBHOOK_PATH = "/get_sertificate_file"


@router.get(WEBHOOK_PATH)
async def webhook_info(container: ContainerDep):
    integration_name = container.config.get("integration_name", "Сертификаты")
    return {
        "status": "info",
        "message": "Этот эндпоинт ожидает POST запросы от AmoCRM",
        "usage": f"Укажите этот URL в настройках интеграции '{integration_name}'",
    }


@router.post(WEBHOOK_PATH)
async def handle_webhook(
    request: Request, background: BackgroundTasks, container: ContainerDep
):
    """Принимает вебхук AmoCRM и мгновенно отвечает 200.

    Генерация сертификата (до десятков секунд) выполняется в фоне —
    AmoCRM не ждёт и не ретраит вебхук по тайм-ауту.
    """
    content_type = request.headers.get("content-type", "")
    if "application/x-www-form-urlencoded" in content_type or "multipart/form-data" in content_type:
        form = await request.form()
        payload = dict(form)
    else:
        try:
            payload = await request.json()
        except Exception:
            return JSONResponse(status_code=400, content={"error": "Некорректные данные вебхука"})

    lead_id = extract_lead_id(payload)
    if not lead_id:
        return JSONResponse(
            status_code=400, content={"error": "Отсутствуют данные о добавлении сделки"}
        )

    logger.info("Вебхук принят, сделка %s поставлена в обработку", lead_id)
    background.add_task(container.certificates.process_lead, lead_id)
    return {"status": "accepted", "lead_id": lead_id}
