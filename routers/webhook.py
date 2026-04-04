import logging
import os

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from certificate.gramotey import Certificate
from config.config import config
from services.amo import AmoService
from services.certificate import upload_and_attach_certificate

logger = logging.getLogger(__name__)
router = APIRouter()


@router.get("/get_sertificate_file")
async def webhook_info():
    integration_name = config.get('integration_name', 'Сертификаты')
    return JSONResponse(content={
        "status": "info",
        "message": "Этот эндпоинт ожидает POST запросы от AmoCRM",
        "usage": f"Укажите этот URL в настройках интеграции '{integration_name}'",
    })


@router.post("/get_sertificate_file")
async def handle_webhook(request: Request):
    try:
        logger.info("Получен новый вебхук")

        # Парсим тело запроса
        content_type = request.headers.get("content-type", "")
        if "application/x-www-form-urlencoded" in content_type:
            form = await request.form()
            webhook_data = dict(form)
        else:
            try:
                webhook_data = await request.json()
            except Exception:
                return JSONResponse(content={"error": "Некорректные данные вебхука"}, status_code=400)

        # Извлекаем lead_id
        lead_id = webhook_data.get('leads[add][0][id]')
        if not lead_id:
            for key in webhook_data:
                if key.startswith('leads[add]') and key.endswith('[id]'):
                    lead_id = webhook_data[key]
                    break
        if not lead_id:
            return JSONResponse(content={"error": "Отсутствуют данные о добавлении сделки"}, status_code=400)

        lead_id = str(lead_id)
        logger.info(f"lead_id: {lead_id}")

        # Получаем клиент и информацию о сделке
        amo_client = AmoService.get_client()
        lead_info = amo_client.get_lead_info(lead_id)
        logger.info(f"Информация о сделке {lead_id} получена")

        # Извлекаем ФИО
        fio_field_id = config.get('fio_field_id')
        fio = amo_client.get_fio_by_field_id(lead_info, fio_field_id)
        if not fio:
            logger.error(f"ФИО не найдено. field_id={fio_field_id}")
            return JSONResponse(content={"error": f"ФИО не найдено в сделке"}, status_code=400)

        logger.info(f"ФИО: {fio}")

        # Создаём сертификат
        cert = Certificate(fio)
        certificate_path = cert.download()
        logger.info(f"Сертификат: {certificate_path}")

        # Загружаем и привязываем
        result = await upload_and_attach_certificate(amo_client, lead_id, fio, certificate_path)

        # Удаляем локальный файл
        try:
            if os.path.exists(certificate_path):
                os.remove(certificate_path)
                logger.info(f"Локальный файл удалён: {certificate_path}")
        except Exception as e:
            logger.error(f"Не удалось удалить файл: {e}")

        return JSONResponse(content=result)

    except Exception as e:
        logger.error(f"Ошибка обработки вебхука: {e}", exc_info=True)
        return JSONResponse(
            status_code=500,
            content={"status": "error", "message": str(e)},
        )
