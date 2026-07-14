from pathlib import Path
from typing import Annotated
from urllib.parse import quote

from fastapi import Depends, HTTPException, Request
from fastapi.templating import Jinja2Templates

from app.container import Container
from app.core.security import COOKIE_NAME, validate_session_token

BASE_DIR = Path(__file__).resolve().parents[2]

templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))


def get_container(request: Request) -> Container:
    return request.app.state.container


ContainerDep = Annotated[Container, Depends(get_container)]


def require_admin(request: Request, container: ContainerDep) -> str:
    """Зависимость: пускает только авторизованного администратора.

    Неавторизованных перенаправляет на /access-denied (303 + Location).
    """
    username = validate_session_token(
        request.cookies.get(COOKIE_NAME), container.settings.secret_key
    )
    if not username:
        raise HTTPException(
            status_code=303,
            headers={"Location": f"/access-denied?next={quote(request.url.path)}"},
        )
    return username


AdminDep = Annotated[str, Depends(require_admin)]
