# Развёртывание

Как поднять платформу локально и в продакшене. Источники фактов: `docker-compose.yml`,
`docker-compose.prod.yml`, `backend/Dockerfile`, `frontend/Dockerfile`, `frontend/nginx.conf`,
`.env.example`, `Makefile`. Смежные документы: [operations.md](operations.md),
[security.md](security.md), [architecture.md](architecture.md), [testing.md](testing.md).

## 1. Требования

- Docker с Compose (локально) и Dokploy с внешней сетью `dokploy-network` (продакшен).
- Python 3.12 и [uv](https://docs.astral.sh/uv/) — если запускать backend без Docker.
- Node.js и npm — если запускать frontend без Docker.

## 2. Переменные окружения

Полный список с комментариями — в `.env.example`. Файл `.env` создаётся копированием:

```bash
cp .env.example .env
```

`.env` не коммитится; в продакшене значения задаются в Environment сервиса Dokploy.

### Обязательные в продакшене

Эти переменные в `docker-compose.prod.yml` подставлены через `${VAR:?…}`: без них
`docker compose` не соберёт конфигурацию и сервисы не стартуют.

| Переменная | Зачем |
|---|---|
| `SECRET_KEY` | подпись JWT access-токенов |
| `ENCRYPTION_KEY` | шифрование токенов ботов и ключей LLM Workspace |
| `POSTGRES_PASSWORD` | пароль PostgreSQL |
| `FRONTEND_ORIGIN` | origin панели для CORS, обычно `https://<домен>` |
| `TELEGRAM_WEBHOOK_BASE_URL` | публичный https-адрес **нашего** API для регистрации webhook. Не адрес прокси Bot API из `TELEGRAM_API_BASE_URL`: если хост совпадает с `TELEGRAM_API_BASE_URL`, активация ассистента вернёт `webhook_status = error` и `setWebhook` не вызывается |

`APP_ENV=production` в prod-compose задан жёстко. При этом значении приложение
отказывается стартовать с dev-значениями `SECRET_KEY` и `ENCRYPTION_KEY`
(`_check_production_secrets` в `backend/app/core/config.py`), а refresh-cookie получает
флаг `Secure`.

`QDRANT_API_KEY` — опционален (`${QDRANT_API_KEY:-}`): при пустом значении backend не
отправляет заголовок `api-key`. Сам контейнер `qdrant` эту переменную не получает вовсе:
авторизация Qdrant не используется, потому что пустая `QDRANT__SERVICE__API_KEY`
трактуется Qdrant как включённая авторизация и даёт 401 на запросы без ключа. Это
безопасно, пока порты Qdrant не публикуются наружу и доступ к нему есть только из сети
`internal`.

### Необязательные, но нужные для полной функциональности

| Переменная | Что теряется без неё |
|---|---|
| `OPENCODE_GO_BASE_URL`, `OPENCODE_GO_API_KEY` | ответы ассистентов и индексация документов: без ключа Workspace и без глобального ключа пользователь получает нейтральный ответ, администраторы — эскалацию, а документы не индексируются (статус `error`). Адрес шлюза обязателен и дефолта в коде нет (`backend/app/shared/llm/resolver.py`): без него `llm_not_configured` даже при заданном ключе Workspace. У проекта шлюз — `https://polza.ai/api/v1` |
| `LLM_CHAT_BASE_URL`, `LLM_CHAT_API_KEY` | отдельный OpenAI-совместимый эндпоинт только для чата (ответы ассистентов, классификатор интентов и подбор переходов сценариев, генерация черновиков, LLM-классификатор темы). Пусто — чат идёт на `OPENCODE_GO_BASE_URL` с общим ключом. При заданном `LLM_CHAT_BASE_URL` ключ `LLM_CHAT_API_KEY` обязателен: глобальный ключ и общий ключ Workspace на чужой эндпоинт не отправляются, без ключа — `llm_not_configured`. Тегирование и vision всегда остаются на глобальном провайдере |
| `LLM_EMBEDDING_BASE_URL`, `LLM_EMBEDDING_API_KEY`, `LLM_EMBEDDING_PROVIDER`, `LLM_EMBEDDING_NUM_CTX` | отдельный эндпоинт эмбеддингов для базы знаний. Пусто — `OPENCODE_GO_BASE_URL` с общим ключом. `LLM_EMBEDDING_PROVIDER` — `openai` (OpenAI-совместимые `/embeddings`, по умолчанию) или `ollama` (`/api/embed`, ключ не нужен, суффикс `/v1` у адреса обрезается); `LLM_EMBEDDING_NUM_CTX` — окно контекста ollama-эмбеддингов (по умолчанию 512). При переопределённом эндпоинте нужен `LLM_EMBEDDING_API_KEY` (кроме `ollama`): общий ключ Workspace и глобальный ключ туда не отправляются. Смена провайдера, адреса или модели требует переиндексации — см. ниже |
| `LLM_ALLOW_PRIVATE_LLM_URLS` | `true` отключает SSRF-проверку приватных и локальных адресов в LLM-URL Workspace (`llm_chat_base_url`, `llm_embedding_base_url`); по умолчанию `false`. Только для разработки и тестов (например, локальная Ollama); в продакшене оставлять `false` |
| `LLM_VISION_MODEL` | распознавание чеков в модуле «Записи»: основная модель vision через шлюз opencode-go, по умолчанию `moonshotai/kimi-k3.1-pro`. Если не ответила ни она, ни запасные, чек не проверяется, клиенту предлагается прислать его позже (попытка не тратится) |
| `LLM_VISION_FALLBACK_MODELS` | запасные vision-модели через запятую, по умолчанию `moonshotai/kimi-k3,openai/gpt-6-luna`: перебор по порядку, если модель упала (ошибка провайдера, таймаут), ответила пусто или без JSON; пустые значения и повторы отбрасываются |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `SMTP_FROM_EMAIL`, `SMTP_USE_TLS` | письма-приглашения и подтверждение email (токен приглашения всё равно возвращается в API). Без SMTP новые пользователи (кроме первого) не подтвердят email и не войдут, а новые приглашённые не смогут подтвердить адрес и принять приглашение: `NullEmailSender` только пишет `warning` без токена |
| `SUPERADMIN_EMAIL`, `SUPERADMIN_PASSWORD` | ручной сид супер-администратора |
| `RATE_LIMIT_ENABLED`, `RATE_LIMIT_REQUESTS`, `RATE_LIMIT_WINDOW_SECONDS` | ограничение частоты запросов (по умолчанию 10 запросов за 60 секунд): вход, регистрация, refresh, тест-чат и другие маршруты по IP |
| `PUBLIC_API_RATE_LIMIT_PER_MINUTE` | лимит запросов одного ключа публичного API в минуту (по умолчанию 60), включая публичные маршруты модуля «Записи»; опрос статуса задачи — в 10 раз выше |
| `TRUSTED_PROXY_NETWORKS` | CIDR доверенных прокси через запятую; пусто — `X-Forwarded-For` игнорируется и IP берётся из адреса соединения. За nginx без значения лимиты считаются по IP контейнера frontend (общий счётчик на всех клиентов). Пример: `TRUSTED_PROXY_NETWORKS=172.16.0.0/12` или фактическая сеть вашего прокси. Невалидный CIDR останавливает запуск |
| `EXTERNAL_KB_ALLOWED_HOSTS` | точные hostname через запятую, которым в `external_kb_url` разрешены приватные и локальные адреса без DNS-проверки; пусто — только `https` с публичными IP. Только для разработки и тестов: в продакшене оставлять пустым |
| `SCENARIO_LIMIT`, `SCENARIO_NODES_LIMIT`, `SCENARIO_GENERATION_LIMIT`, `SCENARIO_GENERATION_RETRIES`, `SCENARIO_INTENT_TIMEOUT_SECONDS`, `SCENARIO_INTENT_CACHE_TTL_SECONDS`, `SCENARIO_INTENT_MIN_CONFIDENCE` | лимиты конструктора сценариев и настройки классификатора интентов; значения по умолчанию — из `backend/app/core/config.py` |
| `BROADCAST_STALE_MINUTES` | порог, после которого зависшая рассылка ставится заново (по умолчанию 15). Проброшена в сервисы backend и worker в `docker-compose.yml`; в `docker-compose.prod.yml` — через общий env-блок `x-backend-env` (backend, worker, migrate). Задаётся через `.env` |
| `RAG_SEARCH_TIMEOUT_SECONDS` | таймаут запроса к внешней базе знаний rag-search (по умолчанию 15 секунд): при превышении внешняя сторона поиска пропускается, диалог отвечает по локальной базе. Необязательная; в `docker-compose.prod.yml` проброшена через общий env-блок `x-backend-env` (backend, worker, migrate). Задаётся через `.env` |
| `MODULES_ARCHIVE_SHA256` | эталонные SHA-256 архивов модулей из GitLab: CSV записей `key@version=<64 hex>`, например `booking@2.0.0=<hex>`. Обязательна для каждой устанавливаемой GitLab-версии, иначе установка отвечает `422 module_integrity_failed`; локальным модулям (`source = local`) не нужна. Невалидная запись останавливает запуск. Проброшена в `backend` и `worker` в `docker-compose.yml` и через `x-backend-env` (backend, worker, migrate) в `docker-compose.prod.yml` |

**Смена эмбеддингов и переиндексация.** Индекс Qdrant строится конкретной конфигурацией
эмбеддингов: провайдер, адрес и модель записываются в Workspace при успешной индексации
документа (`embedding_index_signature`, `embedding_index_model`, `embedding_index_dim`,
миграция `0018_workspace_llm_settings`). После смены `LLM_EMBEDDING_PROVIDER`,
`LLM_EMBEDDING_BASE_URL` или `LLM_EMBEDDING_MODEL` (глобально или в настройках Workspace)
старый индекс становится несовместимым: карточка Workspace отдаёт
`embedding_reindex_required = true`, а пайплайн пропускает поиск по локальной базе —
диалог отвечает без опоры на неё, внешняя база знаний продолжает работать. Вернуть поиск
можно полной переиндексацией: `POST /api/v1/workspaces/{workspace_id}/knowledge/reindex`
(админ) удаляет коллекцию и заново индексирует все документы Workspace; ответ `202`
`{"queued": N}`, считает воркер. Коллекция создаётся с размерностью фактических векторов,
а не `EMBEDDING_DIM`; при смене модели на другую размерность индекс всё равно нужно
перестроить. `EMBEDDING_DIM` (по умолчанию 1536) участвует только в проверке
совместимости: если индекс построен глобальной openai-моделью без переопределений, его
размерность сравнивается с `EMBEDDING_DIM`, и расхождение тоже требует переиндексации.
Новые переменные проброшены в `backend` и
`worker` в `docker-compose.yml` и через `x-backend-env` (backend, worker, migrate) в
`docker-compose.prod.yml`; в продакшене значения задаются в Environment сервиса Dokploy,
после изменения — перезапуск `backend` и `worker` (`Settings` кэшируется процессом).

Секреты генерируются так: `SECRET_KEY` — `openssl rand -hex 32`; `ENCRYPTION_KEY` —
Fernet-ключ либо произвольная строка, из которой он выводится через sha256. Порядок
безопасной смены ключей — в [operations.md](operations.md).

`TRUSTED_PROXY_NETWORKS` и `EXTERNAL_KB_ALLOWED_HOSTS` — списки через запятую; пустые
значения означают «список пуст»: `X-Forwarded-For` не используется, а внешняя база знаний
принимается только по `https` с публичными IP. `TRUSTED_PROXY_NETWORKS` проверяется при
старте (`ip_network`), невалидный CIDR роняет запуск; `EXTERNAL_KB_ALLOWED_HOSTS` приводится
к нижнему регистру, пробелы и пустые элементы отбрасываются. Обе переменные читает
`Settings` (`backend/app/core/config.py`); `EXTERNAL_KB_ALLOWED_HOSTS` нужна и backend, и
worker (внешний поиск в пайплайне), `TRUSTED_PROXY_NETWORKS` — только backend. В
`docker-compose.yml` обе переменные проброшены в сервисы `backend` и `worker`, а в
`docker-compose.prod.yml` — через общий env-блок `x-backend-env` (backend, worker, migrate).
Значения задаются через `.env` (локально) или Environment в Dokploy; по умолчанию пусто.

`MODULES_ARCHIVE_SHA256` — список эталонных SHA-256 архивов GitLab-модулей через запятую:
`key@version=<64 hex>` (ключ — `^[a-z][a-z0-9_]{1,63}$`, версия — semver, хэш — 64
hex-символа; регистр хэша приводится к нижнему, одинаковые дубли схлопываются). Запись
нужна для каждой GitLab-версии, которую ставят на проект: без неё, при несовпадении
sha256 архива или манифеста из архива установка возвращает `422 module_integrity_failed`
(кэш версии не остаётся). Локальные модули из `MODULES_LOCAL_DIR` SHA-256 не требуют,
поэтому в dev-стеке переменную можно не задавать. Неверный формат, ключ, версия или
конфликт хэшей для одной пары `key@version` — `ValueError` при старте. Переменная
проброшена в `backend` и `worker` в `docker-compose.yml` и через `x-backend-env` (backend,
worker, migrate) в `docker-compose.prod.yml`; после изменения значения перезапустите
`backend` и `worker` (`Settings` кэшируется процессом).

**Логирование.** `LOG_LEVEL` (по умолчанию `INFO`) и `LOG_FORMAT` (`text` | `json`)
читают `backend` и `worker`: в `docker-compose.yml` по умолчанию `text`, в
`docker-compose.prod.yml` — `json`. В prod обе переменные заданы в `x-backend-env`
(backend, worker, migrate), в dev — в `environment` сервисов `backend` и `worker`.
В `json` каждая строка содержит `ts`, `level`, `logger`, `message`; `trace_id` пишется у
записи в контексте HTTP-запроса и совпадает с `X-Request-ID` ответа, `exc_info` — у записи
с трейсбеком. Подробности и поиск по `trace_id` — в
[operations.md](operations.md#2-логи).

**Подтверждение email.** Первый зарегистрированный пользователь создаётся
супер-администратором и подтверждённым сразу, `seed-superadmin` тоже выставляет
`is_email_confirmed`. Остальные пользователи входят только после перехода по ссылке из
письма: без настроенного `SMTP_*` письмо не уходит (`NullEmailSender` пишет `warning` без
токена), а `POST /api/v1/auth/login` и `refresh` отвечают `403 email_not_confirmed`;
принять приглашение неподтверждённый пользователь тоже не может. Для рабочего деплоя с
регистрацией и приглашениями SMTP обязателен.

## 3. Локальный запуск (dev)

`docker-compose.yml` поднимает postgres, redis, qdrant, backend, worker и frontend.
Порты публикуются на хост и переопределяются переменными `POSTGRES_PORT`, `REDIS_PORT`,
`QDRANT_HTTP_PORT`, `BACKEND_PORT`, `FRONTEND_PORT` (по умолчанию 5432, 6379, 6333, 8000,
5173).

```bash
make up      # docker compose up -d --build
make logs    # docker compose logs -f
make down    # docker compose down
```

Миграции в dev-стеке не применяются автоматически — отдельного сервиса `migrate` здесь
нет:

```bash
make migrate   # cd backend && uv run alembic upgrade head
make seed      # cd backend && uv run python -m app.cli seed-superadmin
```

Панель из контейнера — `http://localhost:5173`, API напрямую — `http://localhost:8000/api/v1`.
nginx в образе frontend один и тот же для dev и prod: он проксирует `/api/` и
`/media/avatars/` на `backend-internal:8000` (`frontend/nginx.conf`), а остальные адреса
`/media/` (в том числе `/media/documents/...`) и `/media` отвечают `404`. Алиас
`backend-internal` объявлен только в `docker-compose.prod.yml`, поэтому в dev-стеке имя в
сети compose не резолвится; для работы с API локально используйте Vite (`npm run dev` в
`frontend/`) — его `proxy` в `frontend/vite.config.ts` ведёт на `http://localhost:8000`.

## 4. Продакшен (Dokploy)

`docker-compose.prod.yml` рассчитан на деплой «Docker Compose» в Dokploy.

### Сеть и трафик

- Сервисы `backend` и `frontend` подключены к двум сетям: внутренней `internal` и
  внешней `dokploy-network` (объявлена как `external: true`, её создаёт Dokploy).
- У prod-сервисов **нет секции `ports`**: наружу ничего не публикуется, трафик приходит
  только через Traefik Dokploy.
- Домен и TLS настраиваются в Dokploy **на сервисе `frontend`**. Правила роутера
  добавляет Dokploy; в compose остаются только базовые метки
  `traefik.enable=true` и `traefik.docker.network=dokploy-network`.
- nginx в образе frontend отдаёт SPA и проксирует `/api/` и `/media/avatars/` на
  `backend-internal:8000` (`frontend/nginx.conf`), поэтому вебхук Telegram приходит на тот же
  домен: `TELEGRAM_WEBHOOK_BASE_URL` обычно равен `https://<домен>`. Документы базы знаний
  наружу не раздаются: `/media`, `/media/documents/...` и прочие пути под `/media/` отвечают
  `404`; FastAPI монтирует статику только на `MEDIA_ROOT/avatars` по `/media/avatars`
  (`backend/app/main.py`).
- Все внутренние обращения идут по уникальным алиасам `*-internal` в сети `internal`:
  `postgres-internal`, `redis-internal`, `backend-internal`, `qdrant-internal`. Короткие
  имена (`postgres`, `redis`, `backend`, `qdrant`) не используются, потому что `backend`
  и `frontend` подключены ещё и к `dokploy-network`, а там имена общие для всех стеков на
  том же сервере: Docker DNS между сетями порядок не гарантирует, и запрос может уйти в
  чужой контейнер другого стека Dokploy. Так уже случалось с `qdrant` — ответ `401`
  (`Invalid API key` / `Must provide an API key`) от чужого Qdrant. Поэтому
  `DATABASE_URL` указывает на `postgres-internal:5432`, `REDIS_URL` — на
  `redis-internal:6379`, `QDRANT_URL` — на `qdrant-internal:6333`, а nginx фронтенда
  проксирует на `backend-internal:8000`.
- **Заголовки безопасности.** На всех ответах FastAPI (`SecurityMiddleware`,
  `backend/app/core/middleware.py`) и nginx есть `X-Content-Type-Options: nosniff`,
  `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, `Permissions-Policy` и
  `Content-Security-Policy-Report-Only` (политика разрешает Google Fonts и инлайн-стили,
  работает только в режиме отчёта). `Strict-Transport-Security` backend добавляет в
  `production` или для HTTPS-запроса (`X-Forwarded-Proto: https`), nginx — на всех ответах.
  В nginx заголовки заданы на уровне server (SPA, `/api/`, `/media/avatars/`) и повторены
  в `/assets/`, а заголовки backend скрыты `proxy_hide_header`, чтобы браузер не получал
  дубли. При обращении через nginx
  `X-Forwarded-For` учитывается только если адрес peer входит в `TRUSTED_PROXY_NETWORKS`
  (см. раздел 2); иначе лимиты считаются по адресу соединения (IP nginx).

### Сервисы

| Сервис | Роль | Особенности |
|---|---|---|
| `postgres` | PostgreSQL 16 | том `postgres_data`, healthcheck `pg_isready`, в сети `internal` алиас `postgres-internal` (backend ходит по `@postgres-internal:5432`) |
| `redis` | Redis 7 | `--appendonly yes`, том `redis_data`, healthcheck `redis-cli ping`, в сети `internal` алиас `redis-internal` (`REDIS_URL=redis://redis-internal:6379/0`) |
| `qdrant` | Qdrant `v1.19.2` | без авторизации (`environment` не задан), том `qdrant_data`, healthcheck — проверка TCP-порта (в образе нет curl), в сети `internal` алиас `qdrant-internal` (backend ходит по `QDRANT_URL=http://qdrant-internal:6333`) |
| `migrate` | one-shot миграции | `alembic upgrade head`, `restart: "no"`, ждёт healthy postgres |
| `backend` | FastAPI | `uvicorn app.main:app --host 0.0.0.0 --port 8000 --proxy-headers`, том `media_data`, в сети `internal` алиас `backend-internal` (nginx фронтенда ходит на `backend-internal:8000`) |
| `worker` | arq | `arq app.workers.main.WorkerSettings`, том `media_data` |
| `frontend` | nginx + SPA | healthcheck `wget --spider`, подключён к `dokploy-network` |
| `seed-superadmin` | one-shot сид супер-админа | `python -m app.cli seed-superadmin`, профиль `seed`, `restart: "no"`, при обычном деплое не стартует |

У `backend` объявлен `expose: 8000`, у `frontend` — `expose: 80`: порты видны только
внутри сетей Docker и Traefik, `ports` и `container_name` в prod-стеке не используются.
Все сервисы пишут логи в `json-file` с ограничением `max-size: 10m` и `max-file: 3`
(якорь `x-logging`), чтобы логи не заполнили диск хоста.

Тома `media_data` монтируются и в `backend`, и в `worker`: аватары и файлы документов
пишет backend при загрузке, читает worker при индексации. Файлы документов остаются на
томе, но по HTTP не отдаются — статика `/media/avatars` обслуживает только аватары.

### Миграции

`backend` и `worker` ждут завершения `migrate`
(`depends_on: migrate: condition: service_completed_successfully`), поэтому порядок
гарантирован: сначала схема, потом приложение. Healthcheck у `migrate` нет: сервис
одноразовый и с `restart: "no"`, его результат виден по коду выхода и логам. Если миграция
падает, backend и worker не стартуют: смотрите логи сервиса `migrate` в Dokploy.

### Healthcheck'и

| Сервис | Проверка |
|---|---|
| `postgres` | `pg_isready -U … -d …` |
| `redis` | `redis-cli ping` |
| `qdrant` | открытие TCP-порта 6333 |
| `backend` | запрос `http://127.0.0.1:8000/api/v1/live` (40 секунд на старт) |
| `worker` | `arq --check app.workers.main.WorkerSettings` — подтверждает, что воркер живой и отвечает через Redis |
| `frontend` | `wget -q --spider http://127.0.0.1/` |

Воркер не слушает HTTP, поэтому проверяется через `arq --check`: проверка требует живого
Redis и зарегистрированного воркера.

Healthcheck контейнера `backend` проверяет только liveness — `/api/v1/live`: процесс жив и
принимает HTTP, доступность базы и Redis не проверяется. Для readiness-проверки
оркестратором (балансировщик, Kubernetes и т. п.) используйте `/api/v1/ready`: он проверяет
БД и Redis и отвечает `503 {"status": "degraded", "db": ..., "redis": ...}`. Если Redis-клиент
не создан при старте (Redis недоступен или `REDIS_URL` пуст), `/ready` вернёт
`"redis": "skipped"` и `200` при доступной БД. Прежний `/api/v1/health` остаётся для
диагностики доступности базы.

В образе `qdrant/qdrant:v1.19.2` есть `bash`, но нет `curl` и `wget`, поэтому healthcheck
открывает TCP-соединение через `/dev/tcp`.

### Супер-администратор

В продакшене супер-админ автоматически не создаётся: сервис `seed-superadmin` объявлен под
профилем `seed` и при обычном деплое не стартует. Создайте его one-shot сервисом, задав в
Dokploy Environment `SUPERADMIN_EMAIL` и `SUPERADMIN_PASSWORD` (минимум 8 символов):

```bash
docker compose -f docker-compose.prod.yml --profile seed run --rm seed-superadmin
```

В Dokploy это то же самое, если включить профиль `seed` для стека: сервис выполнит команду
после успешного `migrate` и завершится с `restart: "no"`. Команда идемпотентна: если
пользователь существует, ему выставляются флаги `is_superadmin`, `is_email_confirmed` и
`is_active`. Пароль короче 8 символов отклоняется, код выхода — 1. Строка подключения
берётся из `DATABASE_URL` контейнера.

## 5. Чек-лист первого деплоя

1. **Compose-сервис.** В Dokploy создать сервис типа **Compose**, в поле Compose Path
   указать `docker-compose.prod.yml` (build context — корень репозитория).
2. **Окружение.** В Environment сервиса задать обязательные переменные из раздела 2:
   `SECRET_KEY`, `ENCRYPTION_KEY`, `POSTGRES_PASSWORD`, `FRONTEND_ORIGIN`,
   `TELEGRAM_WEBHOOK_BASE_URL`. `APP_ENV=production` уже задан в compose,
   `.env` в репозиторий не коммитится. Если модули ставятся из GitLab, добавьте
   `MODULES_ARCHIVE_SHA256` с эталонными хэшами архивов; для регистрации пользователей
   и приглашений настройте `SMTP_*` — без него новые пользователи не подтвердят email.
   Авторизация Qdrant по умолчанию не используется и
   `QDRANT_API_KEY` задавать не нужно. Чтобы включить её, верните в сервис `qdrant` блок
   `environment` с непустым `QDRANT__SERVICE__API_KEY` и задайте тот же ключ в
   `QDRANT_API_KEY` без пробелов и переводов строки по краям: Qdrant сравнивает значение
   заголовка с сырым значением из env, и хвостовой пробел делает авторизацию невозможной.
3. **Проверка конфигурации** до запуска:

   ```bash
   docker compose -f docker-compose.prod.yml --env-file .env config -q
   ```

   Команда не выводит ничего при успехе и падает, если какая-то `${VAR:?…}` не задана.
4. **Сеть.** Убедиться, что внешняя сеть `dokploy-network` существует (её создаёт Dokploy);
   она уже объявлена в compose как `external: true`.
5. **Деплой.** Развернуть стек и дождаться успешного завершения сервиса `migrate`;
   `backend` и `worker` стартуют только после него.
6. **Домен и HTTPS.** В Dokploy на сервисе `frontend` добавить домен; сервис слушает
   порт **80** (`expose`, `ports` в стеке нет). Traefik сам выпускает сертификат.
   `FRONTEND_ORIGIN` и `TELEGRAM_WEBHOOK_BASE_URL` должны указывать на этот домен.
7. **Health.** Проверить `GET https://<домен>/api/v1/live` (`200` `{"status": "ok"}`),
   `GET https://<домен>/api/v1/ready` (`200` `{"status": "ok", "db": "ok", "redis": "ok"}`;
   без Redis-клиента — `"redis": "skipped"`) и `GET https://<домен>/api/v1/health` —
   ожидается `{"status": "ok", "db": "ok"}`.
8. **Супер-администратор.** Один раз выполнить сид (переменные `SUPERADMIN_EMAIL` и
   `SUPERADMIN_PASSWORD` должны быть заданы):

   ```bash
   docker compose -f docker-compose.prod.yml --profile seed run --rm seed-superadmin
   ```

9. **Webhook Telegram.** Войти в панель, создать Workspace и ассистента, проверить токен
   бота; в карточке ассистента `webhook_status = ok`. Если `error` — сравните хост
   `TELEGRAM_WEBHOOK_BASE_URL` с `TELEGRAM_API_BASE_URL`: они должны различаться. Первый
   зарегистрированный пользователь становится супер-администратором и подтверждён сразу;
   для остальных пользователей и принятия приглашений нужен работающий SMTP и подтверждение
   email по ссылке (`403 email_not_confirmed` без него).
10. **Функциональность.** Загрузить документ в базу знаний до статуса `ready`, написать
    боту в Telegram и получить ответ, проверить тест-чат в панели. Проверить ответы
    `https://<домен>/api/v1/health` и `https://<домен>/`: должны приходить `X-Request-ID` и
    заголовки безопасности (`X-Content-Type-Options`, `X-Frame-Options`,
    `Content-Security-Policy-Report-Only`, HSTS и др.). Аватар ассистента должен открываться
    по `/media/avatars/...`, а `/media/documents/...` — отвечать `404`.
11. **Бэкапы.** Настроить резервное копирование томов `postgres_data` (база),
    `qdrant_data` (векторный индекс) и `media_data` (файлы и аватары). `redis_data` терять
    не страшно: там очереди и кэш. Порядок — в [operations.md](operations.md).

## 6. Откат

Порядок:

1. **Копия данных.** Перед откатом сделать резервную копию `postgres_data`,
   `qdrant_data` и `media_data` (см. [operations.md](operations.md)).
2. **Версия кода.** В сервисе Docker Compose в Dokploy вернуть предыдущий коммит или
   предыдущий успешный деплой и пересобрать стек. Тома при этом не трогаются:
   `docker compose down -v` в продакшене не применять — в томах данные клиентов.
3. **Схема базы.** Миграции сами назад не откатываются: сервис `migrate` выполняет
   `alembic upgrade head` и только вперёд. Если предыдущая версия приложения несовместима
   с новой схемой, откатите миграцию вручную, передав команду сервису `migrate` (compose
   позволяет переопределить `command`):

   ```bash
   docker compose -f docker-compose.prod.yml run --rm migrate alembic downgrade -1
   ```

   Команда меняет схему: выполняйте её только после резервной копии и понимания, какие
   данные затронуты.
4. **Векторы.** Формат payload чанков зафиксирован в
   `backend/app/modules/knowledge/indexing.py`; пока он не менялся, коллекции Qdrant
   совместимы между версиями приложения. Совместимость определяет конфигурация
   эмбеддингов: коллекция создаётся с размерностью фактических векторов, а сигнатура
   индекса (провайдер, адрес, модель) хранится в Workspace. Если откат делается к версии
   с другой конфигурацией эмбеддингов или другим `EMBEDDING_DIM` для глобальной
   openai-модели, документы придётся переиндексировать —
   `POST /api/v1/workspaces/{workspace_id}/knowledge/reindex`; до переиндексации поиск по
   локальной базе пропускается (раздел 2).
5. **Простой.** Backend и worker перезапускаются вместе со стеком; вебхуки Telegram
   остаются зарегистрированными и после простоя продолжают приходить, повторные доставки
   отсекаются идемпотентностью по `update_id`.
6. **Проверка.** Health-эндпоинт, вход в панель, ответ бота в Telegram, статус воркера в
   логах (`arq worker запущен`).
