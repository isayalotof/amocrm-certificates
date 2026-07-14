import logging

from fastapi import APIRouter, Form, Request, status
from fastapi.responses import HTMLResponse, RedirectResponse

from app.api.deps import AdminDep, ContainerDep, templates

logger = logging.getLogger(__name__)
router = APIRouter(tags=["settings"])

_SETTINGS_KEYS = [
    "client_id",
    "client_secret",
    "subdomain",
    "redirect_url",
    "integration_name",
    "fio_field_id",
    "file_field_id",
    "gramotodel_token",
    "doc_id",
]


@router.get("/settings", response_class=HTMLResponse)
async def settings_get(request: Request, container: ContainerDep, _admin: AdminDep):
    values = container.config.all_merged(_SETTINGS_KEYS)
    values["admin_username"] = (
        container.config.get("ADMIN_USERNAME") or container.settings.admin_username
    )
    return templates.TemplateResponse(request, "settings.html", {"settings": values})


@router.post("/settings", response_class=HTMLResponse)
async def settings_post(
    request: Request,
    container: ContainerDep,
    _admin: AdminDep,
    client_id: str = Form(...),
    client_secret: str = Form(...),
    subdomain: str = Form(...),
    redirect_url: str = Form(...),
    integration_name: str = Form(...),
    fio_field_id: str = Form(...),
    file_field_id: str = Form(""),
    gramotodel_token: str = Form(...),
    doc_id: str = Form(...),
    admin_username: str = Form(""),
    admin_password: str = Form(""),
):
    fields = {
        "client_id": client_id.strip(),
        "client_secret": client_secret.strip(),
        "subdomain": subdomain.strip(),
        "redirect_url": redirect_url.strip(),
        "integration_name": integration_name.strip(),
        "fio_field_id": fio_field_id.strip(),
        "file_field_id": file_field_id.strip(),
        "gramotodel_token": gramotodel_token.strip(),
        "doc_id": doc_id.strip(),
    }
    if admin_username.strip():
        fields["ADMIN_USERNAME"] = admin_username.strip()
    if admin_password.strip():
        fields["ADMIN_PASSWORD"] = admin_password.strip()

    try:
        container.config.set_fields(fields)
        return RedirectResponse(url="/", status_code=status.HTTP_303_SEE_OTHER)
    except Exception as e:  # noqa: BLE001 — показываем ошибку на странице
        logger.error("Ошибка сохранения настроек: %s", e)
        return templates.TemplateResponse(
            request,
            "settings.html",
            {
                "settings": fields,
                "messages": [{"type": "danger", "text": f"Не удалось сохранить настройки: {e}"}],
            },
        )
