"""Сквозной тест цикла сертификата с эмуляцией API AmoCRM и Gramotodel."""

import json

import httpx

from app.core.dynamic_config import DynamicConfig
from app.core.settings import Settings
from app.db.repositories import ConfigStore, OperationLog, TokenStore
from app.integrations.amocrm import AmoCRMClient
from app.integrations.gramotodel import GramotodelClient
from app.services.certificates import CertificateService

PDF_BYTES = b"%PDF-1.4 fake certificate content"
FIO = "Иванов Иван Иванович"


class FakeBackends:
    """Обработчик httpx.MockTransport, эмулирующий оба внешних API."""

    def __init__(self):
        self.uploaded_parts: list[bytes] = []
        self.attached_to_lead: list[str] = []
        self.attached_to_field: list[dict] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.endswith("/api/v4/leads/555"):
            if request.method == "GET":
                return httpx.Response(
                    200,
                    json={
                        "id": 555,
                        "custom_fields_values": [
                            {"field_id": 780443, "values": [{"value": FIO}]}
                        ],
                    },
                )
            body = json.loads(request.content)
            self.attached_to_field.append(body)
            return httpx.Response(200, json={"id": 555})
        if "api/v4/account" in url:
            return httpx.Response(200, json={"drive_url": "https://drive.test"})
        if url == "https://drive.test/v1.0/sessions":
            return httpx.Response(
                200,
                json={"upload_url": "https://drive.test/upload/1", "max_part_size": 16},
            )
        if url.startswith("https://drive.test/upload/"):
            self.uploaded_parts.append(request.content)
            done = sum(len(p) for p in self.uploaded_parts) >= len(PDF_BYTES)
            if done:
                return httpx.Response(200, json={"uuid": "file-uuid", "version_uuid": "ver-uuid"})
            next_number = len(self.uploaded_parts) + 1
            return httpx.Response(
                200, json={"next_url": f"https://drive.test/upload/{next_number}"}
            )
        if url.endswith("/api/v4/leads/555/files"):
            self.attached_to_lead.append(json.loads(request.content)[0]["file_uuid"])
            return httpx.Response(200, json={})
        if url == "https://gramotadel.express/api/v1/create/":
            return httpx.Response(200, text="https://gramotadel.express/getfile/abc")
        if url == "https://gramotadel.express/getfile/abc/pdf":
            return httpx.Response(200, content=PDF_BYTES)
        raise AssertionError(f"Неожиданный запрос: {request.method} {url}")


async def test_full_certificate_flow(db):
    backends = FakeBackends()
    transport = httpx.MockTransport(backends)

    settings = Settings(
        secret_key="s",
        admin_password="p",
        subdomain="test",
        client_id="cid",
        client_secret="cs",
        redirect_url="https://cb.test",
        file_field_id="900100",
    )
    tokens = TokenStore(db)
    tokens.save_tokens("valid-access", "valid-refresh")
    config = DynamicConfig(ConfigStore(db), settings, cache_ttl=0)
    config.set_fields({"gramotodel_token": "gt", "doc_id": "42"})
    operations = OperationLog(db)

    amo = AmoCRMClient(config, tokens, db)
    amo._http = httpx.AsyncClient(transport=transport)
    gramotodel = GramotodelClient(httpx.AsyncClient(transport=transport), initial_delay=0)
    service = CertificateService(amo, gramotodel, config, operations)

    await service.process_lead("555")

    # Файл собран из частей ≤ max_part_size и загружен целиком
    assert b"".join(backends.uploaded_parts) == PDF_BYTES
    assert all(len(part) <= 16 for part in backends.uploaded_parts)
    # Прикреплён к сделке и к полю типа file
    assert backends.attached_to_lead == ["file-uuid"]
    assert len(backends.attached_to_field) == 1
    field_value = backends.attached_to_field[0]["custom_fields_values"][0]
    assert field_value["field_id"] == 900100
    assert field_value["values"][0]["value"]["file_uuid"] == "file-uuid"
    # Операция записана в журнал как успешная
    recent = operations.recent(5)
    assert recent[0].status == "success"
    assert recent[0].lead_id == "555"

    await amo.aclose()


async def test_flow_logs_error_when_fio_missing(db):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"id": 777, "custom_fields_values": []})

    settings = Settings(secret_key="s", admin_password="p", subdomain="test")
    tokens = TokenStore(db)
    tokens.save_tokens("valid-access", "valid-refresh")
    config = DynamicConfig(ConfigStore(db), settings, cache_ttl=0)
    operations = OperationLog(db)

    amo = AmoCRMClient(config, tokens, db)
    amo._http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    gramotodel = GramotodelClient(httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    service = CertificateService(amo, gramotodel, config, operations)

    await service.process_lead("777")

    recent = operations.recent(5)
    assert recent[0].status == "error"
    assert "ФИО" in recent[0].detail

    await amo.aclose()
