# Assistent

Мультитенантная платформа для Telegram-ассистентов: клиенты создают Workspace, в нём ассистентов с собственной базой знаний, а ассистенты отвечают пользователям бота по документам.

Ассистенты работают через Telegram Bot API, отвечают по базе знаний (RAG) и эскалируют запросы администраторам. Панель управления — для Owner, Admin и Editor.

## Стек

- **Backend:** Python 3.12, FastAPI, SQLAlchemy (async, asyncpg в prod, aiosqlite в CI), Alembic, arq (фоновые задачи на Redis).
- **Хранилища:** PostgreSQL 16, Redis 7, Qdrant (векторный поиск).
- **Frontend:** React, Vite, Tailwind, библиотека `motion`, sonner.
- **Инфраструктура:** Docker Compose, Dokploy, nginx в образе frontend.

## Структура репозитория

- `backend/` — FastAPI-приложение (`app/modules/*`, `app/workers/` для arq, миграции Alembic, `app/cli.py`).
- `frontend/` — React-приложение (`src/pages`, `src/features`, `src/shared/ui`).
- `docs/` — документация: `user-guide.md`, `scenarios.md`, `architecture.md`, `api.md`, `deployment.md`, `operations.md`, `security.md`, `testing.md`, `decisions.md`, `backlog.md`.
- `openspec/` — спецификации изменений (OpenSpec).
- `docker-compose.yml` — локальный стек разработки.
- `docker-compose.prod.yml` — production-стек для Dokploy.
- `Makefile`, `.env.example`, `.pre-commit-config.yaml`, `.github/workflows/ci.yml`, `CHANGELOG.md`, `LICENSE`, `NOTICE`.

## Локальный запуск

Требования: Docker с Compose, Python 3.12 с [uv](https://docs.astral.sh/uv/), Node.js 24.

1. Скопировать переменные окружения и заполнить обязательные значения:

   ```bash
   cp .env.example .env
   ```

2. Поднять стек через Docker Compose:

   ```bash
   make up          # docker compose up -d --build
   make logs        # логи
   make down        # остановка
   ```

3. Применить миграции и создать Super-admin (учётные данные берутся из `SUPERADMIN_EMAIL` и `SUPERADMIN_PASSWORD`, команда идемпотентна):

   ```bash
   make migrate
   make seed
   ```

Для запуска без Docker:

```bash
cd backend && uv sync          # зависимости Python (только через uv)
cd frontend && npm ci          # зависимости фронтенда
cd frontend && npx playwright install chromium   # браузер для e2e-тестов
```

## Переменные окружения

Полный список — в `.env.example`. Ниже ключевые группы. Поле «Обязательно» указывает, что значение нужно задать явно (в `docker-compose.prod.yml` такие переменные заданы через `?`, сервис не стартует без них).

| Переменная | Обязательно | Назначение |
|---|---|---|
| `SECRET_KEY` | да | Ключ подписи JWT |
| `ENCRYPTION_KEY` | да | Шифрование токенов ботов и ключей Workspace |
| `DATABASE_URL` | да | Строка подключения к PostgreSQL |
| `REDIS_URL` | да | Redis для очередей, кэша и rate limit |
| `QDRANT_URL` | да | Адрес Qdrant |
| `QDRANT_API_KEY` | нет | Ключ API Qdrant. В prod Qdrant работает без авторизации: переменная опциональна (`${QDRANT_API_KEY:-}`), нужна только если авторизацию включали явно (см. [docs/deployment.md](docs/deployment.md#обязательные-в-продакшене)) |
| `FRONTEND_ORIGIN` | да в prod | Origin фронтенда для CORS |
| `TELEGRAM_WEBHOOK_BASE_URL` | да в prod | Публичный https-адрес нашего API для webhook Telegram. Не адрес прокси Bot API: при совпадении хоста с `TELEGRAM_API_BASE_URL` активация вернёт `webhook_status = error` |
| `TELEGRAM_API_BASE_URL` | нет | Адрес Telegram Bot API. По умолчанию — прокси Bot API для РФ (`https://agents-flow-telegram.wotdenike.workers.dev`); для прямого доступа задайте `https://api.telegram.org`, для локальных заглушек — свой адрес |
| `OPENCODE_GO_BASE_URL` | нет | Адрес шлюза LLM. Дефолта в коде нет: без него резолвер возвращает `llm_not_configured` даже при заданном ключе Workspace, поэтому он нужен всегда, когда работают ответы и индексация. У проекта — `https://polza.ai/api/v1` |
| `OPENCODE_GO_API_KEY` | нет | Глобальный ключ LLM (можно задать ключ Workspace) |
| `SUPERADMIN_EMAIL` | нет | Email Super-admin для `make seed` |
| `SUPERADMIN_PASSWORD` | нет | Пароль Super-admin для `make seed` |
| `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD` | `POSTGRES_PASSWORD` да в prod | Параметры PostgreSQL |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `SMTP_FROM_EMAIL`, `SMTP_USE_TLS` | нет | Отправка писем (приглашения, подтверждение) |
| `RATE_LIMIT_ENABLED`, `RATE_LIMIT_REQUESTS`, `RATE_LIMIT_WINDOW_SECONDS` | нет | Лимиты запросов (нужен Redis) |
| `BROADCAST_MAX_PER_HOUR`, `BROADCAST_MESSAGES_PER_SECOND` | нет | Лимит рассылок (по умолчанию 1 в час) и скорость отправки |
| `BROADCAST_STALE_MINUTES` | нет | Порог зависания рассылки в минутах: старше этого времени задача ставится заново (по умолчанию 15). Задаётся через `.env`, действует на backend и worker |
| `ESCALATION_COOLDOWN_SECONDS` | нет | Кулдаун уведомлений администраторам по одному пользователю (по умолчанию 600 секунд) |

Значения секретов в README и в коммитах не указываются: используйте `.env` (он не попадает в git) или переменные окружения Dokploy.

## Тесты и линтеры

- `make test` — тесты backend (`uv run pytest -q`).
- `make lint` — `ruff check` и `ruff format --check` для backend.
- `make fmt` — автоформатирование backend.
- Frontend: `npm --prefix frontend run lint`, `npm --prefix frontend run typecheck`, `npm --prefix frontend run test`, `npm --prefix frontend run build`, e2e — `npm --prefix frontend run e2e`.
- Pre-commit (`.pre-commit-config.yaml`): ruff, gitleaks, detect-private-key, локальные frontend-lint и frontend-typecheck.
- CI (`.github/workflows/ci.yml`): джобы backend и frontend идут параллельно, каждая с `timeout-minutes: 10`. Backend дополнительно проверяет цикл миграций Alembic (upgrade → downgrade → upgrade) на sqlite.

## Развёртывание в Dokploy

Используется `docker-compose.prod.yml` (Docker Compose deploy в Dokploy). Полный
чек-лист с откатом — в [docs/deployment.md](docs/deployment.md#5-чек-лист-первого-деплоя).

1. В Dokploy создать сервис типа **Compose**, в поле Compose Path указать `docker-compose.prod.yml`.
2. Задать в Environment сервиса обязательные переменные (`SECRET_KEY`, `ENCRYPTION_KEY`, `POSTGRES_PASSWORD`, `FRONTEND_ORIGIN`, `TELEGRAM_WEBHOOK_BASE_URL`); для ответов ассистентов нужны ещё `OPENCODE_GO_API_KEY` и `OPENCODE_GO_BASE_URL` (`https://polza.ai/api/v1`). `QDRANT_API_KEY` в prod не требуется: Qdrant работает без авторизации. `.env` в репозиторий не коммитится, секреты хранятся только в UI Dokploy.
3. Сеть `dokploy-network` внешняя: её создаёт Dokploy. У сервисов нет `ports`, только `expose` (`backend` — 8000, `frontend` — 80), поэтому наружу трафик идёт исключительно через Traefik.
4. Домен и HTTPS добавить в Dokploy на сервисе `frontend` (порт 80). nginx в образе frontend отдаёт SPA и проксирует `/api` и `/media` на `backend-internal:8000` — уникальный алиас сети `internal`, потому что в `dokploy-network` короткие имена `backend`, `postgres`, `redis`, `qdrant` общие для всех стеков (см. [docs/deployment.md](docs/deployment.md#сеть-и-трафик)).
5. Сервис `migrate` применяет `alembic upgrade head` до старта backend и worker (`service_completed_successfully`).
6. Проверить webhook Telegram: `TELEGRAM_WEBHOOK_BASE_URL` — публичный https-адрес домена; после активации ассистента в карточке должен быть `webhook_status = ok`.
7. Super-admin автоматически не создаётся. Один раз выполнить сид под профилем `seed` (нужны `SUPERADMIN_EMAIL` и `SUPERADMIN_PASSWORD`):

   ```bash
   docker compose -f docker-compose.prod.yml --profile seed run --rm seed-superadmin
   ```

8. Настроить бэкапы томов `postgres_data`, `qdrant_data`, `media_data` (см. раздел «Эксплуатация»).

Проверка конфигурации перед деплоем:

```bash
docker compose -f docker-compose.prod.yml --env-file .env config -q
```

## Эксплуатация

- **Health-check:** `GET /api/v1/health`. При недоступной БД возвращает `503` с телом `{"status": "degraded", "db": "error"}`.
- **Логи:** `make logs` локально; в Dokploy — вкладка Logs каждого сервиса (`backend`, `worker`, `migrate`).
- **Рассылки:** старт и итог каждой рассылки пишутся в лог воркера (`Рассылка <id>: старт…`,
  `… завершена, sent/failed/blocked`); упавшая задача переводит её в `failed`, а зависшие
  `queued`/`sending` раз в 5 минут подхватывает cron `recover_stale_broadcasts` и досылает
  только `pending`-получателей. Неудачная постановка в очередь возвращает `503 queue_unavailable`
  и сразу помечает рассылку `failed` — висящих записей в `queued` не остаётся.
- **Эскалация:** результат `notify_admins` (`delivered`/`failed`/`skipped`) логируется; если
  уведомление ни одному администратору не доставлено, пользователь получает текст о недоступности
  администратора вместо «Передал ваш вопрос администратору».
- **Резервное копирование:** сохраняйте Docker-тома `postgres_data` (база), `qdrant_data` (векторный индекс) и `media_data` (загруженные файлы и аватары). Redis (`redis_data`) содержит очереди и кэш, его потеря не критична.

## Документация

- [Руководство пользователя](docs/user-guide.md) — как работать в панели и в боте.
- [Конструктор ответов](docs/scenarios.md) — сценарии ответов на холсте: ноды, связи, активация у бота, лимиты, тест-чат, AI-генерация.
- [Архитектура](docs/architecture.md) — компоненты, слои, поток сообщения Telegram, изоляция Qdrant, ключи LLM.
- [REST API](docs/api.md) — маршруты, роли, аутентификация, коды ошибок.
- [Развёртывание](docs/deployment.md) — dev-стек, Dokploy, переменные окружения, чек-лист первого деплоя и откат.
- [Эксплуатация](docs/operations.md) — health, логи, фоновые задачи, бэкапы, ротация ключей, инциденты.
- [Безопасность](docs/security.md) — шифрование секретов, RBAC, rate limit, действия при утечке.
- [Тесты и проверки](docs/testing.md) — pytest, vitest, Playwright, CI и pre-commit.
- [Архитектурные решения](docs/decisions.md) — принятые решения и компромиссы.
- [Бэклог](docs/backlog.md) — что осталось за рамками MVP.
- [Журнал изменений](CHANGELOG.md) — версии и состав изменений.
- [Лицензирование](docs/licensing.md) — что можно без разрешения и как его запросить.
- [Лицензия](LICENSE) — условия использования.

## Лицензия

Проект распространяется по проприетарной лицензии: все права защищены, исходный код открыт для ознакомления. Читать, изучать, запускать и изменять код можно в некоммерческих целях. Коммерческое использование — продажа, платные услуги, SaaS, включение в коммерческий продукт, обучение за плату — допускается только с предварительного письменного разрешения правообладателя (w1do) и по отдельному договору. Распространение копий и сублицензирование без разрешения запрещены. Использование без предварительного письменного разрешения правообладателя запрещено. Код предоставляется «как есть», без гарантий.

Полные условия — в файле [LICENSE](LICENSE), уведомление — в [NOTICE](NOTICE), памятка — в [docs/licensing.md](docs/licensing.md).
