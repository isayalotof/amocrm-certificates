# AmoCRM Certificates

Интеграция AmoCRM: по вебхуку о новой сделке генерирует именной PDF-сертификат
через API [Gramotodel](https://gramotadel.express) и прикрепляет его к сделке.

## Как это работает

```
AmoCRM ──вебхук──▶ POST /get_sertificate_file ──▶ 200 сразу
                                │ (фоновая задача)
                                ▼
                    сделка → ФИО → Gramotodel PDF → загрузка в AmoCRM Drive
                                │
                                ▼
                    файл прикреплён к сделке (+ к полю file_field_id)
```

- Вебхук отвечает мгновенно, генерация сертификата (до десятков секунд)
  выполняется в фоне — AmoCRM не ретраит запрос по тайм-ауту.
- Токены OAuth и настройки хранятся в PostgreSQL и разделяются всеми
  воркерами/репликами.
- Веб-интерфейс администратора: `/` (дашборд с журналом операций),
  `/settings`, `/auth` (авторизация интеграции по коду).

## Быстрый старт

```bash
cp .env.example .env   # заполнить SECRET_KEY, ADMIN_PASSWORD и параметры AmoCRM
docker compose up -d --build
# веб-интерфейс: http://localhost:8080  (логин из ADMIN_USERNAME/ADMIN_PASSWORD)
```

Без Docker:

```bash
pip install -r requirements.txt
uvicorn app.main:app --host 0.0.0.0 --port 8080
```

## Конфигурация

Статическая конфигурация — переменные окружения / `.env`
(см. [.env.example](.env.example)). Динамические настройки редактируются на
странице `/settings` и хранятся в БД; приоритет: **БД → окружение → дефолты**.

Обязательные переменные: `SECRET_KEY`, `ADMIN_PASSWORD` — без них приложение
не стартует.

## Масштабирование

Приложение stateless — состояние только в PostgreSQL:

- **Сессии админки** — HMAC-подписанные cookie, серверного хранилища сессий нет.
- **Токены AmoCRM** — в БД; одноразовый refresh-токен обновляется под
  `pg_advisory_xact_lock`, поэтому конкурентные воркеры/реплики не
  инвалидируют токены друг друга.
- **Файлы** — сертификаты не пишутся на диск, PDF передаётся в память и сразу
  загружается в AmoCRM.

Вертикально: `WEB_CONCURRENCY=N` (число воркеров uvicorn в контейнере).
Горизонтально: `docker compose up --scale app=3` за балансировщиком или
несколько реплик в Kubernetes — дополнительной координации не требуется.

## Разработка

```bash
pip install -r requirements-dev.txt
ruff check .
pytest
```

Тесты используют in-memory SQLite и не требуют PostgreSQL. CI (GitHub Actions)
гоняет линтер, тесты и сборку Docker-образа.

## Структура проекта

```
app/
├── main.py              # создание FastAPI-приложения, lifespan
├── container.py         # контейнер зависимостей (без синглтонов)
├── core/                # настройки, динамическая конфигурация, сессии, логирование
├── db/                  # движок SQLAlchemy, модели, репозитории
├── integrations/
│   ├── amocrm.py        # асинхронный клиент AmoCRM (httpx) + refresh токенов
│   └── gramotodel.py    # асинхронный клиент Gramotodel
├── api/                 # роутеры: вебхук, страницы, авторизация, настройки
└── services/            # оркестрация сертификатов, парсер вебхуков, планировщик
templates/, static/      # веб-интерфейс администратора
tests/                   # pytest (SQLite in-memory)
```

## Эндпоинты

| Метод | Путь | Описание |
|---|---|---|
| POST | `/get_sertificate_file` | Вебхук AmoCRM (создание сделки) |
| GET | `/health` | Проверка живости (200 / 503) |
| GET | `/` | Дашборд администратора |
| GET/POST | `/login`, `/logout` | Вход/выход администратора |
| GET/POST | `/settings` | Настройки интеграции |
| GET/POST | `/auth` | Авторизация AmoCRM по коду |
