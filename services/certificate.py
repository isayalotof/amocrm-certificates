import logging
import os

from fastapi import HTTPException

logger = logging.getLogger(__name__)


async def upload_and_attach_certificate(
    client,
    lead_id: str,
    fio: str,
    certificate_path: str,
) -> dict:
    """Загружает PDF в AmoCRM и прикрепляет к сделке."""
    try:
        file_size = os.path.getsize(certificate_path)
        logger.info(f"Размер сертификата: {file_size} байт")

        upload_session = client.create_upload_session(
            file_name=f"{fio}_certificate.pdf",
            file_size=file_size,
            mime_type='application/pdf',
        )

        if 'upload_url' not in upload_session:
            logger.error(f"Ответ сессии загрузки: {upload_session}")
            raise HTTPException(status_code=500, detail="Не удалось создать сессию загрузки")

        response = client.upload_file_part(
            upload_session['upload_url'],
            certificate_path,
            0,
            upload_session.get('max_part_size', 524288),
        )

        if 'uuid' not in response:
            raise HTTPException(status_code=500, detail="Ошибка при загрузке файла")

        file_uuid = response['uuid']

        # Привязываем к сделке
        client.attach_file_to_deal(lead_id, file_uuid)
        logger.info(f"Файл {file_uuid} привязан к сделке {lead_id}")

        # Привязываем к полю типа file (если настроено)
        from config.config import config
        file_field_id = config.get('file_field_id')
        if file_field_id:
            try:
                field_id = int(file_field_id) if isinstance(file_field_id, str) else file_field_id
                client.attach_file_to_field(
                    entity_id=lead_id,
                    field_id=field_id,
                    file_uuid=file_uuid,
                    version_uuid=response['version_uuid'],
                    file_name=f"{fio}_certificate.pdf",
                    file_size=file_size,
                    entity_type='leads',
                )
                logger.info(f"Файл привязан к полю {field_id}")
            except Exception as e:
                logger.error(f"Ошибка привязки к полю: {e}")
                # Не прерываем — основная операция уже выполнена

        return {
            'status': 'success',
            'message': 'Сертификат создан и прикреплён к сделке',
            'file_uuid': file_uuid,
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Ошибка загрузки/привязки сертификата: {e}")
        raise HTTPException(status_code=500, detail=f"Ошибка при загрузке сертификата: {e}")
