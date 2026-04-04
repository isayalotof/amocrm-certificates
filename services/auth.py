import os
import secrets
import logging
from datetime import datetime, timedelta
from typing import Optional

logger = logging.getLogger(__name__)

COOKIE_NAME = "admin_session"
SESSION_DURATION = timedelta(hours=24)

_active_sessions: dict = {}


def get_admin_username() -> str:
    from config.config import config
    return config.get('ADMIN_USERNAME', 'admin')


def get_admin_password() -> str:
    """Пароль обязателен — нет дефолта."""
    value = os.getenv('ADMIN_PASSWORD') or _get_from_db('ADMIN_PASSWORD')
    if not value:
        raise RuntimeError("ADMIN_PASSWORD не задан")
    return value


def get_secret_key() -> str:
    """SECRET_KEY обязателен — нет дефолта."""
    value = os.getenv('SECRET_KEY') or _get_from_db('SECRET_KEY')
    if not value:
        raise RuntimeError("SECRET_KEY не задан")
    return value


def _get_from_db(key: str):
    try:
        from database.db import RepositoryFactory
        return RepositoryFactory.get_config_repository().get_config_field(key)
    except Exception:
        return None


def create_session(username: str) -> str:
    token = secrets.token_hex(16)
    _active_sessions[token] = {
        'username': username,
        'expires': datetime.now() + SESSION_DURATION,
    }
    return token


def validate_session(token: Optional[str]) -> bool:
    if not token or token not in _active_sessions:
        return False
    session = _active_sessions[token]
    if session['expires'] < datetime.now():
        del _active_sessions[token]
        return False
    return True


def revoke_session(token: Optional[str]) -> None:
    if token and token in _active_sessions:
        del _active_sessions[token]
