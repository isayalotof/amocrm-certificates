import asyncio
import logging
import os

from database.db import RepositoryFactory

logger = logging.getLogger(__name__)


class AmoService:
    """Сервис для работы с AmoCRM API."""

    @staticmethod
    def get_client():
        from CRM.amo.AmoCRM import AmoClientFactory
        try:
            return AmoClientFactory.get_client()
        except Exception as e:
            logger.error(f"Ошибка создания клиента AmoCRM: {e}")
            try:
                RepositoryFactory.get_error_repository().save_error(str(e))
            except Exception:
                pass
            raise

    async def get_account_info(self):
        try:
            client = self.get_client()
            loop = asyncio.get_event_loop()
            response = await loop.run_in_executor(
                None, lambda: client._make_request('GET', f'{client.base_url}/api/v4/account')
            )
            if response and isinstance(response, dict):
                return {
                    'name': response.get('name'),
                    'subdomain': response.get('subdomain'),
                    'authorized': True,
                }
            return None
        except Exception as e:
            logger.error(f"Ошибка получения информации об аккаунте: {e}")
            return None


class ConfigSyncService:
    """Синхронизирует .env → PostgreSQL при старте."""

    def __init__(self):
        self.config_repo = RepositoryFactory.get_config_repository()

    def sync_env_to_database(self):
        load_dotenv_lazy()
        try:
            client_id = os.getenv('client_id')
            client_secret = os.getenv('client_secret')
            subdomain = os.getenv('subdomain')
            redirect_url = os.getenv('redirect_url')

            if not all([client_id, client_secret, subdomain, redirect_url]):
                logger.warning("Не все обязательные параметры найдены в .env")
                return False

            current = self.config_repo.get_config() or {}
            config = {
                'client_id': client_id,
                'client_secret': client_secret,
                'subdomain': subdomain,
                'redirect_url': redirect_url,
            }

            for key in ['authorization_code', 'fio_field_id', 'file_field_id',
                        'gramotodel_token', 'doc_id', 'integration_name',
                        'ADMIN_USERNAME', 'ADMIN_PASSWORD', 'SECRET_KEY']:
                value = os.getenv(key)
                if value:
                    config[key] = value

            # Сохраняем существующие DB-значения, которых нет в .env
            for key, value in current.items():
                if key not in config:
                    config[key] = value

            if self.config_repo.save_config(config):
                logger.info("Конфигурация из .env синхронизирована с БД")
                return True
            return False
        except Exception as e:
            logger.error(f"Ошибка синхронизации конфигурации: {e}")
            return False


def load_dotenv_lazy():
    from dotenv import load_dotenv
    load_dotenv()
