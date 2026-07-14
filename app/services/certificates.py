"""Оркестрация полного цикла: сделка → ФИО → PDF → загрузка в AmoCRM.

Выполняется в фоне (BackgroundTasks), чтобы вебхук AmoCRM получал ответ
мгновенно и не отваливался по тайм-ауту, пока генерируется сертификат.
"""

import asyncio
import logging

from app.core.dynamic_config import DynamicConfig
from app.db.repositories import OperationLog
from app.integrations.amocrm import AmoCRMClient
from app.integrations.gramotodel import GramotodelClient

logger = logging.getLogger(__name__)

OP_CERTIFICATE = "Создание сертификата"


class CertificateService:
    def __init__(
        self,
        amo: AmoCRMClient,
        gramotodel: GramotodelClient,
        config: DynamicConfig,
        operations: OperationLog,
    ):
        self._amo = amo
        self._gramotodel = gramotodel
        self._config = config
        self._operations = operations
        # Защита от дублей: AmoCRM может прислать один вебхук несколько раз
        self._in_flight: set[str] = set()

    async def process_lead(self, lead_id: str) -> None:
        if lead_id in self._in_flight:
            logger.info("Сделка %s уже обрабатывается — дубликат вебхука пропущен", lead_id)
            return
        self._in_flight.add(lead_id)
        try:
            await self._process(lead_id)
            await self._log("success", lead_id, "Сертификат создан и прикреплён")
        except Exception as e:  # noqa: BLE001 — фоновая задача не должна падать молча
            logger.error("Ошибка обработки сделки %s: %s", lead_id, e, exc_info=True)
            await self._log("error", lead_id, str(e))
        finally:
            self._in_flight.discard(lead_id)

    async def _process(self, lead_id: str) -> None:
        lead = await self._amo.get_lead(lead_id)

        fio_field_id = self._config.get("fio_field_id")
        fio = self._amo.extract_field_value(lead, fio_field_id)
        if not fio:
            raise ValueError(f"ФИО не найдено в сделке (field_id={fio_field_id})")
        logger.info("Сделка %s: ФИО '%s'", lead_id, fio)

        token = self._config.get("gramotodel_token")
        doc_id = self._config.get("doc_id")
        if not token or not doc_id:
            raise ValueError("Не настроены gramotodel_token / doc_id")

        pdf = await self._gramotodel.generate_certificate(token, doc_id, fio)

        file_name = f"{fio}_certificate.pdf"
        uploaded = await self._amo.upload_file(file_name, pdf)
        file_uuid = uploaded["uuid"]

        await self._amo.attach_file_to_lead(lead_id, file_uuid)
        logger.info("Файл %s прикреплён к сделке %s", file_uuid, lead_id)

        file_field_id = self._config.get("file_field_id")
        if file_field_id:
            try:
                await self._amo.attach_file_to_field(
                    lead_id=lead_id,
                    field_id=int(file_field_id),
                    file_uuid=file_uuid,
                    version_uuid=uploaded.get("version_uuid", ""),
                    file_name=file_name,
                    file_size=len(pdf),
                )
            except Exception as e:  # noqa: BLE001 — основная операция уже выполнена
                logger.error("Не удалось привязать файл к полю %s: %s", file_field_id, e)

    async def _log(self, status: str, lead_id: str, detail: str) -> None:
        await asyncio.to_thread(
            self._operations.add, OP_CERTIFICATE, status, lead_id, detail
        )
