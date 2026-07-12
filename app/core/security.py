"""Stateless-сессии на HMAC-подписанных cookie.

Токен не хранится на сервере, поэтому авторизация работает при любом числе
воркеров и реплик приложения без общего хранилища сессий.

Формат токена: ``<b64(username)>.<expires_unix>.<hmac_sha256_hex>``.
"""

import base64
import hashlib
import hmac
import secrets
import time

COOKIE_NAME = "admin_session"


def create_session_token(username: str, secret: str, ttl_seconds: int) -> str:
    expires = int(time.time()) + ttl_seconds
    payload = f"{base64.urlsafe_b64encode(username.encode()).decode()}.{expires}"
    signature = _sign(payload, secret)
    return f"{payload}.{signature}"


def validate_session_token(token: str | None, secret: str) -> str | None:
    """Возвращает имя пользователя, если токен подлинный и не истёк."""
    if not token:
        return None
    parts = token.split(".")
    if len(parts) != 3:
        return None
    username_b64, expires_str, signature = parts
    payload = f"{username_b64}.{expires_str}"
    if not hmac.compare_digest(_sign(payload, secret), signature):
        return None
    try:
        if int(expires_str) < time.time():
            return None
        return base64.urlsafe_b64decode(username_b64.encode()).decode()
    except (ValueError, UnicodeDecodeError):
        return None


def verify_credentials(
    username: str, password: str, expected_username: str, expected_password: str
) -> bool:
    """Сравнение, устойчивое к timing-атакам; оба поля проверяются всегда."""
    user_ok = secrets.compare_digest(username.encode(), expected_username.encode())
    password_ok = secrets.compare_digest(password.encode(), expected_password.encode())
    return user_ok and password_ok


def _sign(payload: str, secret: str) -> str:
    return hmac.new(secret.encode(), payload.encode(), hashlib.sha256).hexdigest()
