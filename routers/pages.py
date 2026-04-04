import logging
from datetime import datetime

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.templating import Jinja2Templates

from config.config import config
from services.amo import AmoService

logger = logging.getLogger(__name__)
router = APIRouter()
templates = Jinja2Templates(directory="templates")


@router.get("/", response_class=HTMLResponse)
async def index(request: Request):
    try:
        client = AmoService.get_client()
        tokens = client.token_repo.get_tokens()
        amo_connection = {
            "subdomain": client.subdomain,
            "status": bool(tokens and tokens.get('access_token')),
            "token": bool(tokens and tokens.get('access_token')),
            "token_valid": bool(tokens and tokens.get('access_token')),
            "refresh_token": bool(tokens and tokens.get('refresh_token')),
            "expires_at": tokens.get('expires_at', '') if tokens else '',
        }
        gramotodel = {"status": bool(config.get('gramotodel_token') and config.get('doc_id'))}
        operations = [
            {"date": datetime.now().strftime("%d.%m.%Y %H:%M"), "type": "Обновление токена", "status": "success"},
        ]
        return templates.TemplateResponse(
            "index.html",
            {"request": request, "amo_connection": amo_connection,
             "gramotodel": gramotodel, "operations": operations},
        )
    except Exception as e:
        logger.error(f"Ошибка главной страницы: {e}")
        return templates.TemplateResponse(
            "index.html",
            {"request": request,
             "amo_connection": {"status": False, "subdomain": "не настроен", "token": False, "token_valid": False},
             "gramotodel": {"status": False},
             "operations": [],
             "messages": [{"type": "danger", "text": str(e)}]},
        )


@router.get("/health")
async def health():
    from database.db import DatabaseSingleton
    db_ok = DatabaseSingleton.get_instance().is_connected()
    return JSONResponse(content={"status": "ok" if db_ok else "degraded", "db": db_ok})
