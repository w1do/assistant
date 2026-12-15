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
| `LLM_VISION_MODEL` | распознавание чеков в модуле «Записи»: основная модель vision через шлюз opencode-go, по умолчанию `moonshotai/kimi-k3.1-pro`. Если не ответила ни она, ни запасные, чек не проверяется, клиенту предлагается прислать его позже (попытка не тратится) |
| `LLM_VISION_FALLBACK_MODELS` | запасные vision-модели через запятую, по умолчанию `moonshotai/kimi-k3,openai/gpt-6-luna`: перебор по порядку, если модель упала (ошибка провайдера, таймаут), ответила пусто или без JSON; пустые значения и повторы отбрасываются |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `SMTP_FROM_EMAIL`, `SMTP_USE_TLS` | письма-приглашения и подтверждение email (токен приглашения всё равно возвращается в API) |
| `SUPERADMIN_EMAIL`, `SUPERADMIN_PASSWORD` | ручной сид супер-администратора |
| `RATE_LIMIT_ENABLED`, `RATE_LIMIT_REQUESTS`, `RATE_LIMIT_WINDOW_SECONDS` | ограничение частоты запросов (по умолчанию 10 запросов за 60 секунд) |
| `PUBLIC_API_RATE_LIMIT_PER_MINUTE` | лимит запросов одного ключа публичного API в минуту (по умолчанию 60) |
| `SCENARIO_LIMIT`, `SCENARIO_NODES_LIMIT`, `SCENARIO_GENERATION_LIMIT`, `SCENARIO_GENERATION_RETRIES`, `SCENARIO_INTENT_TIMEOUT_SECONDS`, `SCENARIO_INTENT_CACHE_TTL_SECONDS`, `SCENARIO_INTENT_MIN_CONFIDENCE` | лимиты конструктора сценариев и настройки классификатора интентов; значения по умолчанию — из `backend/app/core/config.py` |
| `BROADCAST_STALE_MINUTES` | порог, после которого зависшая рассылка ставится заново (по умолчанию 15). Проброшена в сервисы backend и worker в `docker-compose.yml`; в `docker-compose.prod.yml` — через общий env-блок `x-backend-env` (backend, worker, migrate). Задаётся через `.env` |
| `RAG_SEARCH_TIMEOUT_SECONDS` | таймаут запроса к внешней базе знаний rag-search (по умолчанию 15 секунд): при превышении внешняя сторона поиска пропускается, диалог отвечает по локальной базе. Необязательная; в `docker-compose.prod.yml` проброшена через общий env-блок `x-backend-env` (backend, worker, migrate). Задаётся через `.env` |

Секреты генерируются так: `SECRET_KEY` — `openssl rand -hex 32`; `ENCRYPTION_KEY` —
Fernet-ключ либо произвольная строка, из которой он выводится через sha256. Порядок
безопасной смены ключей — в [operations.md](operations.md).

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
nginx в образе frontend один и тот же для dev и prod: он проксирует `/api/` и `/media/` на
`backend-internal:8000` (`frontend/nginx.conf`). Алиас `backend-internal` объявлен только в
`docker-compose.prod.yml`, поэтому в dev-стеке имя в сети compose не резолвится; для работы
с API локально используйте Vite (`npm run dev` в `frontend/`) — его `proxy` в
`frontend/vite.config.ts` ведёт на `http://localhost:8000`.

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
- nginx в образе frontend отдаёт SPA и проксирует `/api/` и `/media/` на
  `backend-internal:8000` (`frontend/nginx.conf`), поэтому вебхук Telegram приходит на тот же
  домен: `TELEGRAM_WEBHOOK_BASE_URL` обычно равен `https://<домен>`.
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
пишет backend при загрузке, читает worker при индексации.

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
| `backend` | запрос `http://127.0.0.1:8000/api/v1/health` (40 секунд на старт) |
| `worker` | `arq --check app.workers.main.WorkerSettings` — подтверждает, что воркер живой и отвечает через Redis |
| `frontend` | `wget -q --spider http://127.0.0.1/` |

Воркер не слушает HTTP, поэтому проверяется через `arq --check`: проверка требует живого
Redis и зарегистрированного воркера.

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
   `.env` в репозиторий не коммитится. Авторизация Qdrant по умолчанию не используется и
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
7. **Health.** Проверить `GET https://<домен>/api/v1/health` — ожидается
   `{"status": "ok", "db": "ok"}`.
8. **Супер-администратор.** Один раз выполнить сид (переменные `SUPERADMIN_EMAIL` и
   `SUPERADMIN_PASSWORD` должны быть заданы):

   ```bash
   docker compose -f docker-compose.prod.yml --profile seed run --rm seed-superadmin
   ```

9. **Webhook Telegram.** Войти в панель, создать Workspace и ассистента, проверить токен
   бота; в карточке ассистента `webhook_status = ok`. Если `error` — сравните хост
   `TELEGRAM_WEBHOOK_BASE_URL` с `TELEGRAM_API_BASE_URL`: они должны различаться.
10. **Функциональность.** Загрузить документ в базу знаний до статуса `ready`, написать
    боту в Telegram и получить ответ, проверить тест-чат в панели.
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
   совместимы между версиями приложения. Если откат делается к версии с другим
   `EMBEDDING_DIM`, размерность коллекций не совпадёт и документы придётся переиндексировать.
5. **Простой.** Backend и worker перезапускаются вместе со стеком; вебхуки Telegram
   остаются зарегистрированными и после простоя продолжают приходить, повторные доставки
   отсекаются идемпотентностью по `update_id`.
6. **Проверка.** Health-эндпоинт, вход в панель, ответ бота в Telegram, статус воркера в
   логах (`arq worker запущен`).
