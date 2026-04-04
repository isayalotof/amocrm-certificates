import logging

from fastapi import APIRouter, Cookie, Form, Request, status
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from services.auth import (COOKIE_NAME, SESSION_DURATION, create_session,
                           get_admin_password, get_admin_username,
                           revoke_session, validate_session)
from services.amo import AmoService

logger = logging.getLogger(__name__)
router = APIRouter()
templates = Jinja2Templates(directory="templates")


@router.get("/login", response_class=HTMLResponse)
async def login_get(request: Request, next: str = ""):
    return templates.TemplateResponse("login.html", {"request": request, "next": next})


@router.post("/login", response_class=HTMLResponse)
async def login_post(
    request: Request,
    username: str = Form(...),
    password: str = Form(...),
    next: str = Form(""),
):
    try:
        if username == get_admin_username() and password == get_admin_password():
            token = create_session(username)
            redirect_to = next or "/"
            response = RedirectResponse(url=redirect_to, status_code=status.HTTP_303_SEE_OTHER)
            response.set_cookie(
                key=COOKIE_NAME,
                value=token,
                httponly=True,
                max_age=int(SESSION_DURATION.total_seconds()),
            )
            return response
    except Exception as e:
        logger.error(f"Ошибка при входе: {e}")

    return templates.TemplateResponse(
        "login.html",
        {"request": request, "next": next,
         "messages": [{"type": "danger", "text": "Неверное имя пользователя или пароль"}]},
    )


@router.get("/logout", response_class=HTMLResponse)
async def logout(request: Request, session_token: str = Cookie(None, alias=COOKIE_NAME)):
    revoke_session(session_token)
    response = RedirectResponse(url="/login", status_code=status.HTTP_303_SEE_OTHER)
    response.delete_cookie(key=COOKIE_NAME)
    return response


@router.get("/access-denied", response_class=HTMLResponse)
async def access_denied(request: Request, next: str = ""):
    return templates.TemplateResponse("access_denied.html", {"request": request, "next": next})


@router.get("/auth", response_class=HTMLResponse)
async def auth_get(request: Request):
    if not validate_session(request.cookies.get(COOKIE_NAME)):
        return RedirectResponse(url="/access-denied?next=/auth", status_code=status.HTTP_303_SEE_OTHER)
    try:
        client = AmoService.get_client()
        tokens = client.token_repo.get_tokens() or {}
        amo_connection = {
            "token": bool(tokens.get('access_token')),
            "refresh_token": bool(tokens.get('refresh_token')),
            "expires_at": tokens.get('expires_at', ''),
            "token_valid": bool(tokens.get('access_token')),
        }
        auth_url = f"https://{client.subdomain}.amocrm.ru/oauth2/access_token"
    except Exception as e:
        logger.error(f"Ошибка страницы авторизации: {e}")
        amo_connection = {}
        auth_url = "#"
    return templates.TemplateResponse(
        "auth.html", {"request": request, "auth_url": auth_url, "amo_connection": amo_connection}
    )


@router.post("/auth", response_class=HTMLResponse)
async def auth_post(request: Request, authorization_code: str = Form(...)):
    if not validate_session(request.cookies.get(COOKIE_NAME)):
        return RedirectResponse(url="/access-denied?next=/auth", status_code=status.HTTP_303_SEE_OTHER)
    try:
        client = AmoService.get_client()
        if client.update_authorization_code(authorization_code):
            return RedirectResponse(url="/", status_code=status.HTTP_303_SEE_OTHER)
        return templates.TemplateResponse(
            "auth.html",
            {"request": request,
             "auth_url": f"https://{client.subdomain}.amocrm.ru/oauth2/access_token",
             "amo_connection": {},
             "messages": [{"type": "danger", "text": "Не удалось получить токены по коду авторизации"}]},
        )
    except Exception as e:
        logger.error(f"Ошибка обработки кода авторизации: {e}")
        return templates.TemplateResponse(
            "auth.html",
            {"request": request, "auth_url": "#", "amo_connection": {},
             "messages": [{"type": "danger", "text": str(e)}]},
        )
