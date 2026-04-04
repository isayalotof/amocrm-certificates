import logging
import os
import time
from pathlib import Path

import requests

from config.config import config

logger = logging.getLogger(__name__)


class Certificate:
    GRAMOTODEL_URL = "https://gramotadel.express/api/v1/create/"
    MAX_ATTEMPTS = 5
    INITIAL_DELAY = 2

    def __init__(self, full_name: str):
        self.full_name = full_name
        self.token = config.get('gramotodel_token')
        self.doc_id = config.get('doc_id')

        self.data_dir = Path(__file__).resolve().parent / 'data'
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self._cleanup_old_files()

        self.url_certificate = self._get_certificate_url()
        logger.info(f"URL сертификата: {self.url_certificate}")

    def _cleanup_old_files(self, max_age_hours: int = 24):
        try:
            now = time.time()
            for f in self.data_dir.glob('*.pdf'):
                if (now - f.stat().st_mtime) / 3600 > max_age_hours:
                    f.unlink()
        except Exception as e:
            logger.error(f"Ошибка очистки старых файлов: {e}")

    def _get_certificate_url(self) -> str:
        payload = {
            "secure": self.token,
            "doc_id": self.doc_id,
            "mask": [{"%фио": self.full_name}],
            "result": "link",
        }
        logger.debug(f"Запрос к Gramotodel API: doc_id={self.doc_id}")
        response = requests.post(self.GRAMOTODEL_URL, json=payload)

        if response.status_code != 200:
            raise Exception(f"Ошибка API Gramotodel [{response.status_code}]: {response.text}")

        logger.debug(f"Ответ Gramotodel: {response.text}")

        if response.text.strip().startswith("http"):
            url = response.text.strip()
            return url if url.endswith("/pdf") else url + "/pdf"

        result = response.json()
        if result.get("result") == "success" and result.get("files"):
            return f"https://gramotadel.express/getfile/{result['files'][0]}/pdf"

        raise Exception(f"Неожиданный ответ Gramotodel: {response.text}")

    def download(self) -> str:
        headers = {
            'User-Agent': (
                'Mozilla/5.0 (Windows NT 10.0; Win64; x64) '
                'AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36'
            )
        }
        delay = self.INITIAL_DELAY

        for attempt in range(1, self.MAX_ATTEMPTS + 1):
            try:
                logger.info(f"Скачивание сертификата, попытка {attempt}/{self.MAX_ATTEMPTS}")
                r = requests.get(self.url_certificate, headers=headers, allow_redirects=True)

                if r.status_code == 404 and attempt < self.MAX_ATTEMPTS:
                    logger.info(f"Файл ещё не готов, ожидаю {delay}с")
                    time.sleep(delay)
                    delay *= 1.5
                    continue

                if r.status_code != 200:
                    raise Exception(f"Ошибка скачивания: HTTP {r.status_code}")

                if not r.content:
                    raise Exception("Получен пустой ответ от сервера")

                path = self.data_dir / f'{self.full_name}.pdf'
                path.write_bytes(r.content)
                logger.info(f"Сертификат сохранён: {path} ({os.path.getsize(path)} байт)")
                return str(path)

            except requests.exceptions.RequestException as e:
                logger.error(f"HTTP ошибка при скачивании: {e}")
                if attempt < self.MAX_ATTEMPTS:
                    time.sleep(delay)
                    delay *= 1.5
                else:
                    raise

        raise Exception("Превышено максимальное количество попыток скачивания")
