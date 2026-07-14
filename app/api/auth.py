import asyncio
import logging

from fastapi import APIRouter, Form, Request, status
from fastapi.responses import HTMLResponse, RedirectResponse

from app.api.deps import AdminDep, ContainerDep, templates
from app.core.security import COOKIE_NAME, create_session_token, verify_credentials

logger = logging.getLogger(__name__)
router = APIRouter(tags=["auth"])


@router.get("/login", response_class=HTMLResponse)
async def login_get(request: Request, next: str = ""):
    return templates.TemplateResponse(request, "login.html", {"next": next})


@router.post("/login", response_class=HTMLResponse)
async def login_post(
    request: Request,
    container: ContainerDep,
    username: str = Form(...),
    password: str = Form(...),
    next: str = Form(""),
):
    settings = container.settings
    expected_username = container.config.get("ADMIN_USERNAME") or settings.admin_username
    expected_password = container.config.get("ADMIN_PASSWORD") or settings.admin_password

    if verify_credentials(username, password, expected_username, expected_password):
        token = create_session_token(
            username, settings.secret_key, settings.session_ttl_hours * 3600
        )
        redirect_to = next if next.startswith("/") else "/"
        response = RedirectResponse(url=redirect_to, status_code=status.HTTP_303_SEE_OTHER)
        response.set_cookie(
            key=COOKIE_NAME,
            value=token,
            httponly=True,
            samesite="lax",
            max_age=settings.session_ttl_hours * 3600,
        )
        return response

    logger.warning("Неудачная попытка входа: username=%s", username)
    return templates.TemplateResponse(
        request,
        "login.html",
        {
            "next": next,
            "messages": [{"type": "danger", "text": "Неверное имя пользователя или пароль"}],
        },
    )


@router.get("/logout")
async def logout():
    response = RedirectResponse(url="/login", status_code=status.HTTP_303_SEE_OTHER)
    response.delete_cookie(key=COOKIE_NAME)
    return response


@router.get("/access-denied", response_class=HTMLResponse)
async def access_denied(request: Request, next: str = ""):
    return templates.TemplateResponse(request, "access_denied.html", {"next": next})


@router.get("/auth", response_class=HTMLResponse)
async def auth_get(request: Request, container: ContainerDep, _admin: AdminDep):
    tokens = await asyncio.to_thread(container.tokens.get_tokens) or {}
    subdomain = container.config.get("subdomain")
    return templates.TemplateResponse(
        request,
        "auth.html",
        {
            "auth_url": (
                f"https://{subdomain}.amocrm.ru/oauth2/access_token" if subdomain else "#"
            ),
            "amo_connection": {
                "token": bool(tokens.get("access_token")),
                "refresh_token": bool(tokens.get("refresh_token")),
                "expires_at": tokens.get("expires_at", ""),
                "token_valid": bool(tokens.get("access_token")),
            },
        },
    )


@router.post("/auth", response_class=HTMLResponse)
async def auth_post(
    request: Request,
    container: ContainerDep,
    _admin: AdminDep,
    authorization_code: str = Form(...),
):
    try:
        await container.amo.exchange_authorization_code(authorization_code.strip())
        return RedirectResponse(url="/", status_code=status.HTTP_303_SEE_OTHER)
    except Exception as e:  # noqa: BLE001 — показываем ошибку на странице
        logger.error("Ошибка обмена кода авторизации: %s", e)
        subdomain = container.config.get("subdomain")
        return templates.TemplateResponse(
            request,
            "auth.html",
            {
                "auth_url": (
                    f"https://{subdomain}.amocrm.ru/oauth2/access_token" if subdomain else "#"
                ),
                "amo_connection": {},
                "messages": [{"type": "danger", "text": str(e)}],
            },
        )
