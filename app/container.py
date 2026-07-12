"""Контейнер зависимостей приложения.

Все компоненты создаются один раз в lifespan и передаются явно —
без глобальных синглтонов, что упрощает тестирование и подмену реализаций.
"""

from dataclasses import dataclass

from app.core.dynamic_config import DynamicConfig
from app.core.settings import Settings
from app.db.engine import Database
from app.db.repositories import ConfigStore, OperationLog, TokenStore
from app.integrations.amocrm import AmoCRMClient
from app.integrations.gramotodel import GramotodelClient
from app.services.certificates import CertificateService
from app.services.token_scheduler import TokenRefreshScheduler


@dataclass
class Container:
    settings: Settings
    db: Database
    tokens: TokenStore
    config_store: ConfigStore
    config: DynamicConfig
    operations: OperationLog
    amo: AmoCRMClient
    gramotodel: GramotodelClient
    certificates: CertificateService
    scheduler: TokenRefreshScheduler
