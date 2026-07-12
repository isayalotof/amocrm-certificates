"""Статическая конфигурация процесса: переменные окружения / .env.

Динамические настройки (редактируемые через веб-интерфейс) живут в БД,
см. app.core.dynamic_config.DynamicConfig.
"""

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # Инфраструктура
    database_url: str = "postgresql://postgres:postgres@postgres:5432/amocrm"
    db_pool_size: int = 5
    db_max_overflow: int = 10
    log_level: str = "INFO"

    # Безопасность — обязательные, без дефолтов
    secret_key: str
    admin_password: str
    admin_username: str = "admin"
    session_ttl_hours: int = 24

    # AmoCRM — могут быть заданы позже через веб-интерфейс (хранятся в БД)
    client_id: str | None = None
    client_secret: str | None = None
    subdomain: str | None = None
    redirect_url: str | None = None
    authorization_code: str | None = None
    fio_field_id: str = "780443"
    file_field_id: str | None = None
    integration_name: str = "Сертификаты"

    # Gramotodel
    gramotodel_token: str | None = None
    doc_id: str | None = None

    # Фоновые задачи и кеши
    token_refresh_interval_seconds: int = 12 * 3600
    config_cache_ttl_seconds: float = 30.0

    # Тайм-ауты внешних HTTP-вызовов
    http_timeout_seconds: float = 30.0
