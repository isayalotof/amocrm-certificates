import asyncio
import logging

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, JSONResponse

from app.api.deps import ContainerDep, templates

logger = logging.getLogger(__name__)
router = APIRouter(tags=["pages"])


@router.get("/", response_class=HTMLResponse)
async def index(request: Request, container: ContainerDep):
    try:
        tokens = await asyncio.to_thread(container.tokens.get_tokens) or {}
        recent_ops = await asyncio.to_thread(container.operations.recent, 20)
        has_token = bool(tokens.get("access_token"))
        amo_connection = {
            "subdomain": container.config.get("subdomain") or "не настроен",
            "status": has_token,
            "token": has_token,
            "token_valid": has_token,
            "refresh_token": bool(tokens.get("refresh_token")),
            "expires_at": tokens.get("expires_at", ""),
        }
        gramotodel = {
            "status": bool(
                container.config.get("gramotodel_token") and container.config.get("doc_id")
            )
        }
        operations = [
            {
                "date": op.created_at.strftime("%d.%m.%Y %H:%M"),
                "type": op.type,
                "status": op.status,
            }
            for op in recent_ops
        ]
        return templates.TemplateResponse(
            request,
            "index.html",
            {
                "amo_connection": amo_connection,
                "gramotodel": gramotodel,
                "operations": operations,
            },
        )
    except Exception as e:  # noqa: BLE001 — дашборд должен открываться даже при сбое БД
        logger.error("Ошибка главной страницы: %s", e, exc_info=True)
        return templates.TemplateResponse(
            request,
            "index.html",
            {
                "amo_connection": {
                    "status": False,
                    "subdomain": "не настроен",
                    "token": False,
                    "token_valid": False,
                },
                "gramotodel": {"status": False},
                "operations": [],
                "messages": [{"type": "danger", "text": str(e)}],
            },
        )


@router.get("/health")
async def health(container: ContainerDep):
    db_ok = await asyncio.to_thread(container.db.ping)
    return JSONResponse(
        status_code=200 if db_ok else 503,
        content={"status": "ok" if db_ok else "degraded", "db": db_ok},
    )
