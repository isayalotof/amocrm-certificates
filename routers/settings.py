import logging

from fastapi import APIRouter, Form, Request, status
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from config.config import config
from database.db import RepositoryFactory
from services.auth import COOKIE_NAME, validate_session

logger = logging.getLogger(__name__)
router = APIRouter()
templates = Jinja2Templates(directory="templates")


@router.get("/settings", response_class=HTMLResponse)
async def settings_get(request: Request):
    if not validate_session(request.cookies.get(COOKIE_NAME)):
        return RedirectResponse(url="/access-denied?next=/settings", status_code=status.HTTP_303_SEE_OTHER)
    try:
        stored = RepositoryFactory.get_config_repository().get_config() or {}
        settings = {
            "client_id": stored.get('client_id') or config.get('client_id'),
            "client_secret": stored.get('client_secret') or config.get('client_secret'),
            "subdomain": stored.get('subdomain') or config.get('subdomain'),
            "redirect_url": stored.get('redirect_url') or config.get('redirect_url'),
            "integration_name": stored.get('integration_name') or config.get('integration_name'),
            "fio_field_id": stored.get('fio_field_id') or config.get('fio_field_id'),
            "file_field_id": stored.get('file_field_id') or config.get('file_field_id'),
            "gramotodel_token": stored.get('gramotodel_token') or config.get('gramotodel_token'),
            "doc_id": stored.get('doc_id') or config.get('doc_id'),
            "admin_username": stored.get('ADMIN_USERNAME') or config.get('ADMIN_USERNAME'),
        }
        return templates.TemplateResponse("settings.html", {"request": request, "settings": settings})
    except Exception as e:
        logger.error(f"Ошибка страницы настроек: {e}")
        return templates.TemplateResponse(
            "settings.html",
            {"request": request, "settings": {}, "messages": [{"type": "danger", "text": str(e)}]},
        )


@router.post("/settings", response_class=HTMLResponse)
async def settings_post(
    request: Request,
    client_id: str = Form(...),
    client_secret: str = Form(...),
    subdomain: str = Form(...),
    redirect_url: str = Form(...),
    integration_name: str = Form(...),
    fio_field_id: str = Form(...),
    file_field_id: str = Form(None),
    gramotodel_token: str = Form(...),
    doc_id: str = Form(...),
    admin_username: str = Form(None),
    admin_password: str = Form(None),
):
    if not validate_session(request.cookies.get(COOKIE_NAME)):
        return RedirectResponse(url="/access-denied?next=/settings", status_code=status.HTTP_303_SEE_OTHER)
    try:
        config_data = {
            'client_id': client_id,
            'client_secret': client_secret,
            'subdomain': subdomain,
            'redirect_url': redirect_url,
            'integration_name': integration_name,
            'fio_field_id': fio_field_id,
            'file_field_id': file_field_id,
            'gramotodel_token': gramotodel_token,
            'doc_id': doc_id,
        }
        if admin_username:
            config_data['ADMIN_USERNAME'] = admin_username
        if admin_password:
            config_data['ADMIN_PASSWORD'] = admin_password

        repo = RepositoryFactory.get_config_repository()
        if repo.save_config(config_data):
            return RedirectResponse(url="/", status_code=status.HTTP_303_SEE_OTHER)
        return templates.TemplateResponse(
            "settings.html",
            {"request": request, "settings": config_data,
             "messages": [{"type": "danger", "text": "Не удалось сохранить настройки"}]},
        )
    except Exception as e:
        logger.error(f"Ошибка сохранения настроек: {e}")
        return templates.TemplateResponse(
            "settings.html",
            {"request": request, "settings": {}, "messages": [{"type": "danger", "text": str(e)}]},
        )
