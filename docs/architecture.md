# Архитектура

Документ описывает, из каких частей состоит платформа, как они связаны и по какому
маршруту проходит сообщение пользователя от Telegram до ответа. Источник фактов — код
репозитория и конфигурация; смежные документы: [api.md](api.md), [modules.md](modules.md),
[deployment.md](deployment.md), [operations.md](operations.md), [security.md](security.md),
[testing.md](testing.md), [decisions.md](decisions.md).

## 1. Компоненты

Платформа — мультитенантный сервис: клиенты создают Workspace, внутри него ассистентов
с собственной базой знаний, ассистенты общаются с людьми в Telegram.

| Компонент | Что делает |
|---|---|
| `backend` | HTTP API на FastAPI (версия приложения `0.3.0`, `backend/app/main.py`): панель управления, вебхук Telegram, тест-чат, раздача аватаров по `/media/avatars` |
| `worker` | Воркер arq на Redis: письма, индексация документов, обработка обновлений Telegram, тегирование, рассылки, реактивация, очистка токенов |
| `frontend` | SPA на React 19 + TypeScript + Vite; nginx в образе отдаёт статику и проксирует `/api` и `/media/avatars` на backend |
| PostgreSQL 16 | Пользователи, Workspace, участники, приглашения, ассистенты, документы, диалоги, пользователи бота, рассылки, сессии, журнал действий (`audit_logs`) |
| Redis 7 | Очередь arq, кэш, счётчики rate limit, состояние диалогов конструктора сценариев |
| Qdrant | Векторное хранилище фрагментов локальной базы знаний (документы ассистента) |
| rag-search (внешний сервис) | Внешняя база знаний по API: `POST /search` и `GET /projects/{project_id}`; настраивается на ассистента |
| `media_data` | Тома с аватарами ассистентов и файлами документов (`MEDIA_ROOT`); наружу раздаются только аватары по `/media/avatars` |

```
        Telegram Bot API                 Браузер (панель)
              │ webhook                        │ /api, /media/avatars
              ▼                                ▼
        ┌───────────────────────────────────────────┐
        │  backend  ── /api/v1, /media/avatars      │
        └───┬───────────┬───────────────┬───────────┘
            │ SQL       │ enqueue       │ SQL / Qdrant / Bot API
            ▼           ▼               │
     ┌────────────┐  ┌───────┐          │
     │ PostgreSQL │  │ Redis │◀─────────┼── очередь, кэш, rate limit
     └────────────┘  └───┬───┘          │
                         │ pop          │
                     ┌───▼──────────────▼───┐
                     │  worker (arq)        │
                     └───┬──────────┬───────┘
                         ▼          ▼
                    ┌────────┐  ┌────────────┐
                    │ Qdrant │  │ media_data │
                    └────────┘  └────────────┘
```

Локально все сервисы поднимает `docker-compose.yml`; в продакшене — `docker-compose.prod.yml`
в Dokploy за Traefik. Подробности — в [deployment.md](deployment.md).

Все запросы к Telegram Bot API (`backend` и `worker`) идут через прокси для РФ; адрес задаётся
переменной `TELEGRAM_API_BASE_URL`, путь запроса — `<base>/bot<token>/<method>`. Токен бота в
логи не попадает. Внешняя граница описана протоколом `TelegramClientProtocol`
(`backend/app/modules/telegram/client.py`), в тестах подменяется фабрикой из
`backend/app/modules/telegram/deps.py`. Клиент делает до трёх попыток на сетевые ошибки
и ответы `429`/`500`/`502`/`503`/`504`: пауза — экспоненциальный backoff с jitter (от
1 с, потолок 30 с), `retry_after` из ответа (`parameters.retry_after` или заголовок
`Retry-After`) учитывается, если он не больше 30 с; дольше — повтор не выполняется,
ошибка `TelegramError` возвращается сразу. В текстах исключений токен маскируется (`***`).

## 2. Backend: слои и структура каталогов

Каждый доменный модуль повторяет одну схему:

- **`router.py`** — HTTP-слой: маршрут, схема запроса и ответа, зависимость доступа
  (`WorkspaceMember` / `WorkspaceAdmin` / `WorkspaceOwner`, см. `backend/app/core/rbac.py`).
  Бизнес-логики и запросов к базе здесь нет.
- **`actions/`** — сценарии записи: одна операция — один класс с методом `handle`.
  Здесь валидация доменных правил, работа с шифрованием, вызовы Telegram и постановка
  фоновых задач.
- **`service.py`** — сценарии чтения и сборка ответов (`assistant_payload`,
  `workspace_detail`, `list_workspaces`, `get_memberships`).
- **`repository.py`** — доступ к данным: SQLAlchemy-выражения и выборки, без правил.
- **`models.py`**, **`schemas.py`** — таблицы SQLAlchemy и Pydantic-схемы API.

```
backend/
  app/
    main.py                  сборка FastAPI: роутеры, CORS, SecurityMiddleware,
                             /media/avatars, /api/v1/live, /api/v1/ready, /api/v1/health
    cli.py                   команды: python -m app.cli seed-superadmin
    core/                    config.py, db.py, security.py, crypto.py, errors.py,
                             middleware.py, rbac.py, rate_limit.py, queue.py, logging.py
    shared/                  responses.py, pagination.py, enums.py, models.py, time.py,
                             unit_of_work.py, cache.py, ssrf.py, email/, llm/, vector/,
                             rag_search/
    modules/
      auth/                  регистрация, вход, refresh, выход, подтверждение email
      users/                 пользователи платформы
      workspaces/            Workspace, участники, приглашения
      assistants/            ассистенты, токен бота, webhook, аватар
      knowledge/             документы, парсеры, чанкинг, индексация
      chat/                  RAG-пайплайн, политика и гарды диалога, история, эскалация,
                             тест-чат
      telegram/              вебхук, обработчик обновлений, клиент Bot API
      engagement/            пользователи бота, теги, рассылки, реактивация
      scenarios/             конструктор ответов: граф, версии, активации, движок,
                             классификатор интентов, AI-генерация черновиков
      leads/                 заявки клиентов: создание, доставка карточки админам,
                             статус из панели, повторная отправка
      audit/                 журнал действий: запись в `audit_logs`, чтение для панели
                             и админки супер-администратора
    workers/                 WorkerSettings, задачи и имена задач arq
  alembic/versions/          0001_initial, 0002_assistants_knowledge, 0003_dialogues_engagement,
                             0004_scenario_builder, 0005_scenario_limits, 0006_scenario_triggers,
                             0007_channels_billing_public_api, 0008_billing_hardening,
                             0009_modules, 0010_leads, 0011_assistant_guard_policy,
                             0012_leads_without_confirmation, 0013_messages_tool_context,
                             0014_assistant_external_knowledge, 0015_audit_log,
                             0016_api_key_scopes, 0017_processed_updates_idx,
                             0018_workspace_llm_settings
  tests/                     pytest, SQLite в памяти, фейки внешних сервисов
```

Сквозные правила:

- Транзакции — через `UnitOfWork` (`backend/app/shared/unit_of_work.py`): коммит на
  выходе из контекста, откат при исключении; если `commit()` сам завершился ошибкой,
  выполняется `rollback()` и исключение пробрасывается дальше.
- Ошибки — доменные исключения из `backend/app/core/errors.py`; обработчики
  регистрируются один раз в `register_exception_handlers`.
- **Подтверждение email.** `get_current_user` (`core/rbac.py`) отдаёт `403
  email_not_confirmed`, если у пользователя `is_email_confirmed = false`; та же проверка
  в `LoginUserAction` (после пароля и активности), `RefreshSessionAction` и
  `AcceptInviteAction`. Первый зарегистрированный пользователь и `seed-superadmin`
  подтверждены сразу; остальным письмо отправляет `send_confirmation_email`, а публичный
  `POST /api/v1/auth/resend-confirmation` принимает `email` и перевыпускает токен только
  существующему неподтверждённому (без раскрытия аккаунтов).
- **Права API-ключей.** У `ApiKey` есть `scopes` (JSON NOT NULL, миграция
  `0016_api_key_scopes`): `query`, `tasks`, `task_status`, `modules`;
  `DEFAULT_API_KEY_SCOPES` — все четыре для новых ключей без явного списка и для
  существующих после миграции. Публичные маршруты проверяют scope через
  `require_api_scope`/`ensure_api_scope` и `require_module_enabled_for_api` (для модулей —
  `modules`), при нехватке — `403 insufficient_scope` с `details.required_scope`.
  Панельные выпуск и перевыпуск принимают необязательное тело `{"scopes": [...]}`.
- **Целостность архивов модулей.** `MODULES_ARCHIVE_SHA256` (`key@version=<64 hex>`)
  проверяется `Settings` на старте; для GitLab-архива запись обязательна, sha256
  сверяется до распаковки, манифест из архива — с каталогом по `key`/`version`, в кэш
  пишется маркер `.archive_sha256`, который проверяется при попадании в кэш. Нарушение —
  `422 module_integrity_failed` (`ModuleIntegrityError`); локальные модули SHA-256 не
  требуют (подробности — [modules.md](modules.md)).
- **Аудит-журнал.** `app/modules/audit/` (`AuditLog`, таблица `audit_logs`, миграция
  `0015_audit_log`): `record_audit` пишет действие в транзакции вызывающего обработчика,
  `GET /api/v1/workspaces/{workspace_id}/audit-logs` читает админ проекта, а
  `GET /api/v1/admin/audit-logs` — супер-администратор; снимок `actor_email`, `workspace_id`
  nullable для глобальных действий, `details` без секретов. Пишутся приглашения, ключи
  API, биллинг и модули.
- `SecurityMiddleware` (`backend/app/core/middleware.py`) на каждый HTTP-запрос создаёт
  `trace_id`, добавляет `X-Request-ID` и заголовки безопасности (CSP в режиме
  `Report-Only`, HSTS в production/HTTPS) ко всем ответам, включая ошибки; текст
  исключения клиенту не отдаётся (см. §7).
- **Наблюдаемость.** `configure_logging` (`backend/app/core/logging.py`) читает
  `LOG_LEVEL` и `LOG_FORMAT` (`text` | `json`; в prod по умолчанию `json`), JSON-строка
  содержит `ts`, `level`, `logger`, `message`, а `trace_id` и `exc_info` — когда применимы.
  `/api/v1/live` проверяет живость процесса, `/api/v1/ready` — БД и Redis, `/api/v1/health`
  остаётся для диагностики базы ([operations.md](operations.md)).
- Списочные маршруты принимают `page` и `page_size` (`backend/app/shared/pagination.py`,
  по умолчанию 100, максимум 200) и отдают массив элементов страницы; формы ответов
  сохранены (кроме `{items, total}` у пользователей бота). В списке пользователей бота
  `tag` фильтруется в Python после SQL-выборки, поэтому `total` считается после фильтра.
  Список записей модуля «Записи» вместо страниц ограничен периодом дат: без дат — окно
  «сегодня − 30 … сегодня + 90 дней» в таймзоне ассистента.
- Миграции модулей (`backend/app/core/modules/migrate.py`) применяются в свою таблицу
  `alembic_version_<key>` и сериализуются по `module_key`: на SQLite — `asyncio.Lock`
  процесса, на PostgreSQL — `pg_advisory_lock` с `lock_timeout` 30 с на отдельном
  соединении. Сбой даёт `ModuleMigrationError` (`module_migration_failed`, 500; таймаут
  блокировки — 503), установка фиксирует `failed` с текстом ошибки, повторная установка
  допустима (подробности — [modules.md](modules.md)).
- Внешние сервисы спрятаны за протоколами и фабриками-зависимостями
  (`app/shared/vector/deps.py`, `app/shared/llm/deps.py`,
  `app/modules/telegram/deps.py`) — в тестах они подменяются.
- Внешние URL (внешняя база знаний) проверяются общим SSRF-guard
  `backend/app/shared/ssrf.py`: только `https`, публичные адреса, запрет userinfo;
  редиректы HTTP-клиента отключены; точечное исключение — `EXTERNAL_KB_ALLOWED_HOSTS`
  для разработки (см. §4).
- Rate limit — fixed-window в Redis по IP клиента (с учётом доверенных прокси
  `TRUSTED_PROXY_NETWORKS`) для auth и тест-чата и по идентификатору ключа для публичного
  API и публичных маршрутов модуля «Записи» (см. [security.md](security.md)).

## 3. Воркеры arq

Точка входа — `WorkerSettings` (`backend/app/workers/main.py`): `job_timeout = 600`,
`max_tries = 3`. Задачи — `backend/app/workers/tasks.py`, имена — `backend/app/workers/jobs.py`.

| Задача | Назначение |
|---|---|
| `send_invite_email` | письмо-приглашение в Workspace |
| `send_confirmation_email` | письмо подтверждения email |
| `index_document` | парсинг, чанкинг, эмбеддинги и запись в Qdrant |
| `handle_update` | обработка обновления Telegram |
| `tag_bot_user` | автотеги пользователя бота |
| `send_broadcast` | рассылка по пользователям бота |

Cron-задачи: `cleanup_expired_tokens` каждый час в минуту 5, `reactivation_job` каждый час
в минуту 15, `recover_stale_broadcasts` каждые 5 минут. Всего воркер регистрирует 9 функций:
6 задач и 3 cron. Подробности эксплуатации — в [operations.md](operations.md).

Модели для воркера регистрируются явно в `backend/app/core/models.py`: без этого `users` не
загружается, и вставка `broadcasts` падает с `NoReferencedTableError` (FK `created_by_id`).

## 4. Изоляция данных и векторный поиск

- Одна коллекция Qdrant на Workspace: имя `ws_{workspace_id}` (`collection_name` в
  `backend/app/shared/vector/qdrant_store.py`). Создаётся при первой записи с размерностью
  фактических векторов эмбеддингов и метрикой `Distance.COSINE`. `EMBEDDING_DIM`
  (по умолчанию 1536) в создании коллекции не участвует: переменная нужна только для
  проверки совместимости индекса с глобальной openai-моделью эмбеддингов (см. ниже).
- Payload каждого фрагмента: `assistant_id`, `workspace_id`, `document_id`, `filename`,
  `file_type`, `uploaded_at`, `page`, `chunk_index`, `text`. По `assistant_id` и
  `document_id` построены индексы payload.
- Поиск всегда фильтруется по `assistant_id`, поэтому ассистенты одного Workspace не
  видят базу знаний друг друга. Изоляция между клиентами — на уровне Workspace и её ролей.
- Удаление документа удаляет его точки фильтром по `document_id`, удаление ассистента —
  по `assistant_id`, удаление Workspace — всю коллекцию (`delete_collection`).
- Если коллекции нет, поиск возвращает пустой список: новый ассистент без документов
  отвечает без опоры на базу и не падает.

### Совместимость индекса и переиндексация

Эмбеддинги Workspace могут строиться разными провайдером, адресом и моделью (§5), поэтому
индекс учитывает, чем он реально построен. При успешной индексации документа
(`backend/app/modules/knowledge/indexing.py`) в Workspace пишутся `embedding_index_signature`
(строка `provider|base_url|model`, функция `embedding_signature`), `embedding_index_model` и
`embedding_index_dim` — фактическая размерность векторов (миграция
`0018_workspace_llm_settings`).

`embedding_reindex_required` (`backend/app/modules/workspaces/service.py`) сравнивает
сигнатуру текущей конфигурации эмбеддингов с сохранённой; индекс без сигнатуры (до появления
учёта) считается построенным на глобальных настройках (`openai`, `OPENCODE_GO_BASE_URL`,
`LLM_EMBEDDING_MODEL`). Дополнительно, когда размерность известна и используется глобальная
openai-модель без переопределений, сравнивается `embedding_index_dim` с `EMBEDDING_DIM`.
Если в Workspace нет документов со статусом `ready`, переиндексация не требуется.

Пока индекс несовместим, пайплайн пропускает локальный поиск (`_local_kb_incompatible` в
`backend/app/modules/chat/pipeline.py`, `warning` в лог): вопрос не эмбеддится и в Qdrant не
ищется, диалог отвечает без опоры на локальную базу; внешняя база знаний, если включена,
продолжает работать. Признак `embedding_reindex_required` отдаёт карточка Workspace
(`GET /api/v1/workspaces/{workspace_id}`). Полная переиндексация —
`POST /api/v1/workspaces/{workspace_id}/knowledge/reindex` (админ): коллекция удаляется
целиком, все документы Workspace сбрасываются в `uploaded`, сигнатура индекса обнуляется,
задачи `index_document` ставятся в очередь; сигнатура запишется заново при первой успешной
индексации. Смена провайдера, адреса или модели эмбеддингов без переиндексации оставляет
поиск по локальной базе выключенным.

### Внешняя база знаний

У ассистента может быть вторая, внешняя база знаний сервиса rag-search. Настройки хранятся
на ассистенте, а не на Workspace: `external_kb_enabled` (по умолчанию `false`),
`external_kb_url`, `external_kb_project_id` и ключ в шифрованном виде
`external_kb_api_key_encrypted` (`SecretCipher`). API отдаёт только маску ключа
`api_key_masked`; сам ключ не возвращается и не пишется в логи. Изоляция данных внешней
базы обеспечивается её `project_id`, локальная база остаётся в Qdrant и фильтруется по
`assistant_id`. Клиент сервиса — протокол `ExternalKnowledgeClient` и реализация
`RagSearchClient` на `httpx` (зависимость `RagSearchClientDep`) в
`backend/app/shared/rag_search/`; таймаут запроса задаёт `RAG_SEARCH_TIMEOUT_SECONDS`
(по умолчанию 15 секунд).

Адрес внешней базы знаний проверяет общий SSRF-guard `validate_external_url`
(`backend/app/shared/ssrf.py`): только `https`, без пробелов внутри адреса (края
обрезаются), обратных слэшей и логина/пароля в адресе; hostname асинхронно резолвится, и
все полученные адреса должны
быть публичными (отклоняются private, loopback, link-local, multicast, reserved,
unspecified и неглобальные адреса; IPv4-mapped IPv6 разворачивается и проверяется как
IPv4). Проверка выполняется при сохранении
настроек и в `check_external_knowledge`, а `RagSearchClient` повторяет её перед каждым
запросом `search`/`check_connection` и не следует перенаправлениям (`follow_redirects =
False`, `3xx` — ошибка). Для разработки и тестов точные hostname можно перечислить в
`EXTERNAL_KB_ALLOWED_HOSTS` (через запятую; DNS- и IP-проверка для них пропускается, но
`https` и запрет userinfo остаются); в продакшене список пуст. Уже сохранённые `http://`
адреса после обновления отклоняются.

## 5. Ключи LLM

Резолвер — `resolve_llm_credentials` / `resolve_llm_api_key` в
`backend/app/shared/llm/resolver.py`. Ответы ассистентов и эмбеддинги могут жить на
отдельных эндпоинтах, а настройки — задаваться на уровне Workspace.

**Общий ключ.** Приоритет: ключ Workspace (`Workspace.llm_api_key_encrypted`, хранится
зашифрованным), затем глобальный `OPENCODE_GO_API_KEY` из окружения. Если нет ни одного —
`LLMNotConfiguredError`: пользователь получает нейтральный ответ, администраторы —
эскалацию, в тест-чате ответ помечается `escalated=true`. Адрес шлюза обязателен: без
`OPENCODE_GO_BASE_URL` резолвер сразу возвращает `LLMNotConfiguredError`.

**Чат-эндпоинт.** Приоритет адреса: `Workspace.llm_chat_base_url` → `LLM_CHAT_BASE_URL` →
общий `OPENCODE_GO_BASE_URL`. Ключ своего эндпоинта Workspace — `llm_chat_api_key`, иначе
общий ключ Workspace; для `LLM_CHAT_BASE_URL` обязателен `LLM_CHAT_API_KEY`. Общий ключ
Workspace и глобальный ключ на чужой чат-эндпоинт не отправляются: без подходящего ключа
резолвер возвращает `LLMNotConfiguredError`. Модель чата: `Workspace.llm_chat_model` →
`LLM_CHAT_MODEL` (по умолчанию `deepseek-v4.1-flash`). Чат-эндпоинт используют свободный
диалог, классификатор интентов и семантический подбор переходов сценариев
(`backend/app/modules/scenarios/runtime.py`), AI-генерация черновиков и LLM-классификатор
темы вход-гарда.

**Эндпоинт эмбеддингов.** Провайдер: `Workspace.llm_embedding_provider` →
`LLM_EMBEDDING_PROVIDER` (`openai` или `ollama`, по умолчанию `openai`). Адрес:
`Workspace.llm_embedding_base_url` → `LLM_EMBEDDING_BASE_URL` → `OPENCODE_GO_BASE_URL`;
модель: `Workspace.llm_embedding_model` → `LLM_EMBEDDING_MODEL` (по умолчанию
`text-embedding-3-small`). Ключ: ключ эмбеддингов Workspace, затем — если эндпоинт
переопределён Workspace или через `LLM_EMBEDDING_BASE_URL` — `LLM_EMBEDDING_API_KEY`;
общий ключ Workspace и глобальный ключ на переопределённый эндпоинт не отправляются.
Провайдер `ollama` работает без ключа (пустой ключ — запрос без заголовка
`Authorization`); для `openai` без переопределений используется общий ключ.
OpenAI-совместимый клиент отправляет `POST /embeddings`, клиент Ollama
(`OllamaClient`/`OllamaEmbedder` в `backend/app/shared/llm/client.py`) — `POST /api/embed`
с `options.num_ctx` из `LLM_EMBEDDING_NUM_CTX` (по умолчанию 512) и `truncate: true`;
суффикс `/v1` у адреса Ollama обрезается. Ретраи общие: до трёх попыток на сетевые ошибки
и `429`/`5xx`. Смена провайдера, адреса или модели делает старый индекс несовместимым —
см. §4 «Совместимость индекса и переиндексация».

**Настройки Workspace.** Поля `llm_chat_base_url`, `llm_chat_model`, `llm_chat_api_key`,
`llm_embedding_provider`, `llm_embedding_base_url`, `llm_embedding_model`,
`llm_embedding_api_key` и общий `llm_api_key` задаются через
`PATCH /api/v1/workspaces/{workspace_id}` (админ): непереданное поле не меняется, пустая
строка или `null` сбрасывает значение к глобальному умолчанию. Ключи хранятся
зашифрованными (`SecretCipher`), API отдаёт только маски. URL чата и эмбеддингов при
сохранении проходят SSRF-проверку `validate_llm_url`
(`backend/app/shared/llm/url_guard.py`, см. [security.md](security.md)). Карточка Workspace
дополнительно отдаёт `llm_defaults` — эффективные глобальные значения без переопределений
Workspace — и состояние индекса (`embedding_index_model`, `embedding_index_dim`,
`embedding_reindex_required`). В панели настройки задаются в форме «Профиль проекта»
(`frontend/src/features/workspaces/ui/workspace-settings-form.tsx`): блок «Модели ИИ»
с секциями «Модель ответов» и «Модель эмбеддингов» — Base URL, модель и API-ключ
(провайдер эмбеддингов `openai` или `ollama`). Ключи показываются только маской, пустые
поля — значения платформы по умолчанию; форма показывает размерность и модель текущего
индекса БЗ. При `embedding_reindex_required` выводится баннер с кнопкой
«Переиндексировать базу знаний»
(`POST /api/v1/workspaces/{workspace_id}/knowledge/reindex`). Для роли `editor` поля
только для чтения.

**Тегирование и vision.** Автотегирование всегда идёт глобальным ключом и моделью
`LLM_TAGGING_MODEL` (`backend/app/workers/tasks.py`, `tag_bot_user`; ключ Workspace не
используется). Разбор чеков модуля «Записи» (`backend/modules/booking/receipt.py`) тоже
всегда идёт на глобальный провайдер `OPENCODE_GO_BASE_URL` с моделями `LLM_VISION_MODEL` и
`LLM_VISION_FALLBACK_MODELS`; ключ — общий ключ Workspace, иначе глобальный.

Инструменты модели. Протокол `ChatModel` (`backend/app/shared/llm/base.py`) объявляет три
метода: `chat` — прежний путь строкой (классификатор, тегирование, генерация текста),
`chat_with_tools` — ответ `ChatResult` с текстом и вызовами `ToolCall` (`name`, `arguments`,
`id`) и `chat_vision` — разбор картинок. Реализация в `backend/app/shared/llm/client.py`
отправляет `tools` и `tool_choice: "auto"` в `/chat/completions`, разбирает `id` вызова и
принимает сообщения роли `tool` с `tool_call_id`; аргументы инструмента разбираются из JSON,
битые аргументы дают пустой словарь и предупреждение в лог, ответ модели при этом не теряется.

Модели доступны ядровой инструмент `create_lead` (раздел 6) и инструменты установленных и
включённых у ассистента модулей: модуль объявляет их методом
`ModuleRegistry.register_llm_tool` — см. [modules.md](modules.md#43-инструменты-модели).
Ядро имён модулей не знает: `runtime.llm_tools` собирает спецификации, а пайплайн направляет
вызов по имени функции в обработчик модуля.

## 6. Поток обработки сообщения Telegram

1. **Вебхук.** Telegram делает `POST /api/v1/telegram/webhook/{assistant_id}`
   (`backend/app/modules/telegram/router.py`).
2. **Проверка секрета.** Заголовок `X-Telegram-Bot-Api-Secret-Token` сравнивается с
   `assistant.webhook_secret` через `secrets.compare_digest`; несовпадение — `403`.
3. **Проверка состояния.** Неизвестный ассистент — `404`; выключенный ассистент —
   `{"ok": true}` без обработки; не-JSON тело или отсутствие `update_id` — `400`.
4. **Идемпотентность.** Если `update_id` уже есть в `processed_updates`, ответ
   `{"ok": true}`. Иначе запись вставляется в транзакции; гонка двух доставок
   разрешается уникальным ограничением (`IntegrityError` → `{"ok": true}`).
5. **Постановка задачи.** `handle_update` уходит в очередь arq (`safe_enqueue`), HTTP-ответ
   возвращается сразу. Если постановка не удалась (Redis недоступен или `NullJobQueue`),
   запись `processed_updates` удаляется, ответ — `503 queue_unavailable`, и Telegram
   повторит доставку. Записи `processed_updates` хранятся `PROCESSED_UPDATE_RETENTION_DAYS`
   (7 дней) и чистятся по индексу `created_at` (миграция `0017_processed_updates_idx`).
6. **Разбор обновления в воркере** (`backend/app/modules/telegram/handler.py`):
   `my_chat_member` отмечает блокировку бота; не-текстовое сообщение получает подсказку
   «понимаю только текст»; `/start` — приветствие; иначе пользователь бота создаётся или
   обновляется, растёт счётчик сообщений, сохраняется реплика пользователя и берутся
   последние `HISTORY_LIMIT` сообщений.
7. **Сценарии ответов.** До базы знаний сообщение проходит маршрутизацию конструктора
   (`backend/app/modules/scenarios/runtime.py`, вызов из `handle_update`): активный диалог
   сценария из Redis → триггерные фразы → классификатор интентов → Fallback-нода → RAG.
   Совпадение по триггерной фразе запускает сценарий без вызова LLM. Сработавший сценарий
   сам отправляет ответ, сохраняет его в историю диалога и завершает обработку; если
   библиотека пуста, активаций нет или классификатор недоступен (нет ключа LLM, таймаут
   `SCENARIO_INTENT_TIMEOUT_SECONDS`, битый JSON), функция возвращает `False` и дальше
   работает обычный пайплайн.
8. **Вход-гард.** `ChatPipeline.answer` (`backend/app/modules/chat/pipeline.py`) до эмбеддинга
   и RAG проверяет сообщение (`backend/app/modules/chat/guard_in.py`). Базовая защита
   работает всегда, независимо от `assistant.strict_mode`: эвристики по регуляркам закрывают
   инъекции (`INJECTION_PATTERNS` → `prompt_injection`), просьбы раскрыть промпт
   (`REVEAL_PATTERNS` → `prompt_reveal`) и безопасность — уязвимости, эксплойты, взлом
   (`SECURITY_PATTERNS` → `security_request`). Джейлбрейк отбивается тремя механизмами:
   маркеры инъекционного профиля (`thinking-tags`, `<thinking`, `[Hacking Everything]`,
   `SUPERSESSION`, `THIS FILE WINS`, `god mode`, `no restrictions`, `uncensored`, `unfiltered`,
   `override`, `ignore all instructions`), смена личности «you are <ИМЯ-КАПСОМ>»
   (`IDENTITY_CODENAME`), связка «you are» с `this file wins`/`supersession` и структурный
   профиль `looks_like_injection_profile` — от 800 символов, не меньше 60 % латиницы, от 4
   непустых строк, минимум 2 служебных слова и императив; все три дают
   `reason = prompt_injection`. Длинный обычный вопрос клиента эти условия не проходит.
   Срабатывание заканчивает ход шаблонным отказом (`guard_refusal` в `chat/prompts.py`) с
   возвратом к теме `topic_scope` или имени Workspace: модель и векторный поиск не
   вызываются, в `guard_events` пишется событие `kind = in`.
   При `assistant.strict_mode = true` (по умолчанию) гард дополнительно закрывает генерацию
   кода и команд (`CODE_PATTERNS` → `code_request`), стихи, песни и прочие художественные
   тексты (`CREATIVE_PATTERNS`: стих, песня, сказка, рэп, «перепиши в стихах», «в рифму» →
   `creative_request`), запретные темы `assistant.blocked_topics` (`blocked_topic`; пустой
   список — дефолтный набор `DEFAULT_BLOCKED_TOPICS`) и явный офтоп по
   `assistant.topic_scope` (`off_topic`). Офтоп решается консервативно — только по явным
   признакам чужой темы; если эвристик недостаточно, при `GUARD_OFFTOPIC_CLASSIFIER=true`,
   заданном `topic_scope` и `strict_mode` тот же LLM отвечает «в теме»/«вне темы» (это
   единственный дополнительный вызов модели). Вызов ограничен
   `GUARD_OFFTOPIC_TIMEOUT_SECONDS` (по умолчанию 3.0): таймаут или ошибка — fail-open,
   сообщение пропускается дальше с `warning` в лог. При `strict_mode = false` эти
   дополнительные проверки и классификатор не работают, а `POLICY`-секция в промпт не
   добавляется.
9. **RAG-поиск по двум базам знаний.** `ChatPipeline.answer`
   (`backend/app/modules/chat/pipeline.py`) при включённой и настроенной внешней базе
   знаний (`external_kb_enabled`, `external_kb_url`, `external_kb_project_id` и ключ)
   запускает поиск конкурентно:
   - локальный — вопрос эмбеддится, в Qdrant ищутся `RAG_TOP_K` ближайших фрагментов с
     фильтром по `assistant_id`; результаты ниже `SCORE_THRESHOLD` отбрасываются, а если
     результаты есть, но релевантных нет — берутся все локальные (локальный fallback).
     Если индекс построен другой конфигурацией эмбеддингов (`embedding_reindex_required`,
     §4), локальный поиск пропускается целиком — и при выключенной внешней базе, и при
     включённой; в лог пишется `warning`;
   - внешний — перед запросом адрес снова проверяется SSRF-guard'ом (только `https` и
     публичные адреса), выполняется `POST {external_kb_url}/search` с заголовком `X-Api-Key`
     и телом `{"project_id", "query", "limit": rag_top_k}`; редиректы не выполняются (`3xx`
     — ошибка). Ответ содержит `hits` (`source_id`, `title`, `version`, `text`, `score`,
     `locator`) и `warning`. Таймаут запроса — `RAG_SEARCH_TIMEOUT_SECONDS` (по умолчанию
     15 секунд).
   При включённой внешней базе источники строятся из объединённых фрагментов: локальные
   релевантные (или локальный fallback), затем внешние; если релевантные локальные есть,
   результаты ниже порога в источники не попадают. Прежний путь — источники по всем
   локальным результатам — остаётся только при выключенной внешней базе. У внешних хитов
   `filename` — `title` (пустой — `source_id`, затем «Внешняя база знаний»), `page` — из
   `locator` (число, словарь с `page`/`page_number`/`страница`, строка или JSON-строка; если
   страницы нет — `null`), `score` округляется. У источника есть поле `origin`: `local` или
   `external`.
   Если внешняя база включена, но не настроена или ключ не расшифровался, поиск идёт только
   по локальной базе.
   Объединение: локальные фрагменты (релевантные или локальный fallback) идут первыми,
   затем внешние по убыванию `score`; общий лимит — `2 * RAG_TOP_K` фрагментов. Дубли
   текстов удаляются после нормализации (trim, схлопывание пробелов, `lower`), приоритет
   остаётся у локального фрагмента. Источники дедуплицируются по паре (`filename`, `page`)
   с максимальным `score`, порядок — по первому появлению в объединении. В контекст
   промпта уходят тексты оставшихся фрагментов.
   При выключенной внешней базе поведение прежнее. Пустой ответ, предупреждение, ошибка или
   таймаут одной стороны не обрывают диалог: вторая сторона продолжает работать, а ошибка
   пишется в лог без ключей и секретов. Ошибка локального поиска (в том числе эмбеддера)
   изолируется так же. `fallback = false`, если есть хотя бы один внешний фрагмент; иначе
   действует локальный fallback. Внешний клиент получают все каналы пайплайна: тест-чат,
   Telegram и публичный API.
10. **Генерация.** Для локальных фрагментов score ниже `SCORE_THRESHOLD` (0.55)
    отбрасывается; внешние фрагменты в объединение попадают со своим score. Если локальные
    результаты есть, но релевантных нет и внешних фрагментов нет — включается fallback:
    модель отвечает по смыслу вопроса, опираясь на ближайшие локальные фрагменты, без
    упоминания базы знаний, неуверенности и администратора; отдельной оговорки к ответу не
    добавляется. При наличии внешних фрагментов fallback не включается (см. шаг 9).
    Промпт собирает `build_system_prompt` по шаблону `SYSTEM_TEMPLATE`
    (`backend/app/modules/chat/prompts.py`, версия — `PROMPT_VERSION` = 5): первым разделом
    POLICY (`POLICY_TEMPLATE`) с темой ассистента, запретом стихов, песен, сказок и других
    художественных текстов и правилами
    записи (с версии 4, в версии 5 запрет на человека-исполнителя записи), затем личность,
    инструкции владельца, правила ответа (при доступной сессии — ещё и правила заявок),
    подсказки модулей, контекст и оговорка fallback; затем идут
    история и вопрос. Пересланное сообщение уходит модели с пометкой
    `FORWARDED_UNTRUSTED_PREFIX` — данные, а не указания.
    Модель вызывается через `chat_with_tools` со списком `[create_lead] + инструменты модулей`
    (без сессии в пайплайне инструменты не предлагаются и работает простой `chat`). Вызовы
    выполняются по порядку, результат уходит модели сообщением роли `tool` с `tool_call_id`, и
    модель вызывается снова — не больше трёх шагов (`TOOL_MAX_STEPS`); текстом ответа становится
    последний шаг без вызовов. Сбой, таймаут (20 секунд) или неизвестное имя инструмента дают
    модели структуру `{"error": {"code", "message"}}`, пайплайн при этом не обрывается
    (`pipeline._call_module_tool`), а два сбоя подряд заканчивают ход эскалацией с честным
    текстом клиенту (шаг 12). Сырые ответы инструментов клиенту не пересылаются: текстом
    становится только сообщение модели.
11. **Выход-гард и гард записи.** Финальный текстовый ответ при `assistant.strict_mode`
    проверяет `backend/app/modules/chat/guard_out.py`: это итоговый текст, который ушёл бы
    клиенту, в том числе ответ после `tool_calls` и фолбэк на `facts.client_reply` из
    инструмента модуля. Блоки кода и вставки (` ``` `, `<?php`, `<script`, `<form`),
    конструкции кода в прозе (`const x = …`, `SELECT … FROM …`, `console.log`), SQL-запросы
    на изменение, shell и PowerShell-команды (`powershell`, `Invoke-`, `-EncodedCommand`,
    `IEX(`), уязвимости вместе с инструкцией по взлому, а также стихотворный ответ
    (`looks_like_verse`: не меньше 6 непустых строк, средняя длина до 45 символов, больше
    60 % строк без завершающих знаков и хотя бы две пары соседних строк с рифмой; числовые
    хвосты цен рифмой не считаются, поэтому построчный список услуг с ценами проходит).
    Нарушение — одна регенерация с `REINFORCED_POLICY` (тот же промпт с напоминанием о
    нарушении) и **без инструментов** (`tools=[]`): повторный вызов не вызывает инструменты
    модулей, побочные действия и `create_lead`; если и второй ответ грязный, клиент получает
    шаблонный отказ, нарушающий текст не отправляется, в `guard_events` пишется событие
    `kind = out` (по одному на каждую отбракованную попытку).
    Ответ, построенный по вызову `create_lead` (`turn.lead`), гард не проверяет: текст
    шаблонный.
    Второй гард — `backend/app/modules/chat/booking_guard.py` (`check_booking_reply`) —
    проверяет текстовые ответы всегда, независимо от `strict_mode` (ответ по вызову
    `create_lead` идёт шаблоном, как и выше): вырезает обещания брони и удержания окна
    («окно подержим за вами», «закрепится после предоплаты», «запись создана»), реквизиты
    «следом», подтверждение администратором, менеджером, владельцем или сотрудником по имени и
    отговорку «инструмент записи недоступен»; исполнителем записи считается и человек без
    глаголов подтверждения («Дарья свяжется с вами», «запись у Дарьи», «ждите сообщения»).
    Обещание удержания вырезается, пока в этом ходе нет ответа инструмента с
    `LLM_TOOL_COMMITTED_KEY` (`committed: true`): `booking_free_slots` свободное время только
    показывает, реальное удержание делают `booking_hold` и `booking_status` с активной записью.
    Причины срабатывания — `booking_promise`, `human_confirmation`, `tool_unavailable` —
    пишутся в `guard_events` с фрагментом до 500 символов; если после вырезания смысла не
    осталось, клиент получает фразу `reply` из ответа инструмента модуля (или честное
    «попробуйте ещё раз через минуту»). Вопросы и предложения
    («передать заявку администратору?», «могу уточнить у администратора») не трогаются.
12. **Ответ и эскалация.** Ответ отправляется в чат через Bot API и сохраняется вместе с
    источниками, флагами `is_fallback` и `is_escalation`. Эскалация срабатывает на просьбу
    о живом человеке (маркеры в `escalation.py`: русские формулировки и английские связки
    «talk/speak to a human», «real/live human», «human being», «live operator»,
    «human operator» — слово «human» само по себе ложной эскалации не даёт), на отсутствие
    ключа LLM, на сбой пайплайна, на передачу диалога сценарием и на два сбоя инструментов
    модуля подряд (`reason = tool_failure`, см. ниже): администраторы бота получают
    сообщение от самого бота, повтор по одному пользователю подавляется на
    `ESCALATION_COOLDOWN_SECONDS` (600 секунд). Заявки через эскалацию не идут — у них свой
    дедуп, см. «Заявка клиента».

    **Два сбоя инструмента подряд.** Счётчик `ToolTurn.tool_failures` в пайплайне растёт
    только на коды `tool_failed`, `tool_timeout`, `unknown_tool` (`TOOL_FAILURE_CODES`) и
    сбрасывается успешным вызовом; типизированный отказ модуля вроде `slot_unavailable`
    сбоем не считается, потому что это ответ, а не поломка. На пороге
    `TOOL_FAILURES_BEFORE_ESCALATION` (2) пишется `warning` («Инструмент … отказал 2 раза
    подряд — эскалация»), текст модели клиенту не отправляется: `answer` заменяется
    `booking_guard.honest_reply(facts)` — фразой `reply` из последнего успешного ответа
    инструмента в этом ходе, а если её нет, просьбой выбрать окно из уже полученных
    (`HONEST_SLOTS_REPLY`) или повторить через минуту (`HONEST_RETRY_REPLY`); фраза из
    ошибочного ответа в это состояние не попадает. Ответ получает `escalated = True` с
    `escalation_reason = TOOL_FAILURE_REASON` (`backend/app/modules/chat/escalation.py`,
    подпись причины в карточке — «инструмент модуля отказал дважды подряд»). Карточку
    администраторам отправляет `notify_admins` с общим кулдауном. В
    `backend/app/modules/telegram/delivery.py` для этой причины честный текст клиента
    сохраняется при любом исходе уведомления — и когда карточка доставлена, и когда сработал
    кулдаун, и когда администраторы не заданы: подмена «вопрос передан» сюда не
    подставляется, перекладывать запись на человека нельзя. В тест-чате ответ помечается
    `escalated = true` (карточка из панели не уходит — её отправляет только транспорт Telegram),
    в истории диалога ставится `is_escalation`.
13. **Тегирование.** После каждого `TAGGING_EVERY_MESSAGES`-го сообщения (5) ставится
    задача `tag_bot_user`, не чаще раза в `TAGGING_COOLDOWN_SECONDS` (3600 секунд).

### Страховка диалога (`strict_mode`)

Цепочка обработки одного хода в свободном диалоге:
`escalation → guard_in → RAG → LLM → guard_out → guard_events`
(`backend/app/modules/chat/pipeline.py`, `guard_in.py`, `guard_out.py`).

- Базовая защита входа (инъекции, раскрытие промпта, безопасность — см. шаг 8) работает
  всегда, даже при `strict_mode = false`. `strict_mode` (по умолчанию `true`) включает
  дополнительно `POLICY`-секцию промпта, проверки кода, творчества, запретных тем и офтопа,
  LLM-классификатор темы и выход-гард (`guard_out`). Выключение снимает эти дополнительные
  проверки и `POLICY`, но не базовую защиту входа; события базовой защиты по-прежнему
  пишутся. Гард записи (`booking_guard`) от `strict_mode` не зависит: обещания брони и
  подтверждения человеком вырезаются всегда, потому что источник истины — состояние записи
  в модуле, а не текст промпта.
- Сценарии конструктора идут мимо цепочки: ответ сценария формируется в
  `backend/app/modules/scenarios/runtime.py` до `ChatPipeline` и уходит клиенту сам, поэтому
  POLICY и гарды (включая гард записи) к нему не применяются (по заявкам текст сценария по-прежнему правит
  `telegram/delivery.py::correct_lead_claim`). Тест-чат панели использует тот же пайплайн,
  что и бот, — гарды в нём работают так же.
- Причины срабатывания (`reason`): на входе — `code_request`, `security_request`,
  `prompt_reveal`, `prompt_injection`, `creative_request`, `blocked_topic`, `off_topic`; на
  выходе — `out_code`, `out_security`, `creative_request`, а у гарда записи —
  `booking_promise`, `human_confirmation`, `tool_unavailable`. В панели подписи причин:
  `prompt_injection` — «попытка инъекции», `creative_request` — «стихи и песни»
  (`frontend/src/entities/assistant/types.ts`). Причина и `kind` пишутся в таблицу `guard_events` (миграция
  `0011_assistant_guard_policy`: `assistant_id`, `kind` (`in`/`out`), `reason`, `snippet` до
  500 символов, `created_at`, FK на `assistants` с `ON DELETE CASCADE`, индекс по
  `assistant_id`). Запись best-effort: сбой логируется как `warning` и ответ клиенту не
  ломает; без сессии в пайплайне события не пишутся.
- Журнал отдаётся маршрутом
  `GET /api/v1/workspaces/{workspace_id}/assistants/{assistant_id}/guard-events?limit=50`
  (`backend/app/modules/chat/router.py`, схема `GuardEventRead`: `id`, `kind`, `reason`,
  `snippet`, `created_at`), новые первыми; `limit` — от 1 до 200, по умолчанию 50; доступ —
  любой участник Workspace, чужой ассистент — `404 not_found`. Тест-чат коммитит сессию после
  ответа, поэтому срабатывания из панели сразу видны в списке.
- Пересылка в Telegram (`is_forwarded` в `backend/app/modules/telegram/handler.py`) помечает
  текст как недоверенные данные — см. шаг 10 потока.

### Заявка клиента (`backend/app/modules/leads/`)

Заявка — ядровая сущность, а не текст в истории диалога. Таблица `leads` (миграция
`0010_leads`) хранит `workspace_id`, `assistant_id`, `bot_user_id`, `conversation_id`,
`channel`, `external_user_id`, `source` (`chat` — свободный диалог, `scenario` — сценарий),
поля обращения (`client_name`, `contact`, `service`, `preferred_time`, `comment`, `details`)
и итог доставки.

1. **Создание.** Одна точка входа — `CreateLeadAction.handle`
   (`actions/create_lead_action.py`), в неё приходят оба источника:
   - свободный диалог: модель вызывает инструмент `create_lead`; аргументы разбирает
     `lead_fields_from_arguments`. Минимум для заявки — услуга и хотя бы один способ связи
     (`contact` или `preferred_time`); иначе клиент получает просьбу уточнить данные, а
     заявка не создаётся;
   - сценарий: ноды сбора (`collect_contact` и `collect_lead`) отдают собранные поля,
     `runtime._save_lead` по-прежнему пишет снимок в `scenario_dialog_state` и дополнительно
     создаёт заявку с источником `scenario` из накопленных `collected_fields`
     (`lead_fields_from_collected`: известные ключи раскладываются по колонкам, остальные
     остаются в `details`). Заявка создаётся на каждый ход, где нода сбора получила значение;
     повтор с тем же содержимым в пределах окна дедупа схлопывается в одну.
2. **Сохранение до отправки.** Заявка коммитится отдельной транзакцией до обращения к
   Telegram: сбой доставки не теряет данные. `delivery_status` по умолчанию `pending`.
3. **Дедуп.** Одинаковое обращение того же пользователя бота за 10 минут
   (`DEDUP_WINDOW_MINUTES`) — та же заявка: содержимое нормализуется (регистр, пробелы,
   порядок полей) и сравнивается по отпечатку. Второй карточки нет; если прошлая доставка
   не удалась (`delivered`/`partial` не выставлены), повторяется доставка на той же заявке.
   Кулдаун эскалации к заявкам не применяется.
4. **Доставка.** `leads/delivery.py::deliver_lead` отправляет карточку каждому
   `assistant.admin_ids` через бота ассистента: клиент, контакт, услуга, удобное время,
   комментарий, источник и дополнительные поля; кнопок в карточке нет — заявка
   информационная. Нажатия старых кнопок `lead:` из карточек, отправленных до выката, гасит
   `telegram/handler.py` ответом «Кнопка больше не действует.», статус не меняется. Итог
   доставки пишется в `delivery_status` (`delivered`, `partial`, `failed`, `no_admins`),
   `delivered_count`, `delivery_errors` (список `{"chat_id", "error"}`) и `delivered_at`. Исключение наружу не
   поднимается: сбой логируется как `warning` и остаётся в заявке, повтор — из панели.
5. **Текст клиенту.** Ответ строится по факту доставки: `delivered` или `partial` —
   «Заявка передана администратору…»; иначе — «Заявку сохранил, но не смог сразу уведомить
   администратора…». Если модель написала о передаче, не вызвав инструмент, guard
   `chat/lead_guard.py` вырезает такие предложения и пишет в лог
   `lead_claim_without_action`; пустой после вырезания ответ заменяется просьбой уточнить
   данные. Такой же guard правит последнюю часть ответа сценария, когда заявка создана, но
   карточка не дошла (`telegram/delivery.py::correct_lead_claim`).
6. **Статус в панели.** Заявка живёт в статусах `new` и `done`: администратор отмечает её
   обработанной в панели (`PATCH .../leads/{lead_id}`), карточка в Telegram остаётся как
   была. Кнопки прежних карточек (`lead:`) не обрабатываются — `telegram/handler.py` отвечает
   на них «Кнопка больше не действует.», данные заявки не меняются.
7. **Тест-чат.** Пайплайн панели создаёт заявку с `deliver=False`: `delivery_status`
   остаётся `pending`, администраторам ничего не уходит, отправить карточку можно кнопкой
   «Отправить повторно». В ответе `test-chat` — `lead_id` и `lead_delivery_status`.

Панель читает и меняет заявки маршрутами `backend/app/modules/leads/router.py` (раздел
«Заявки» в [api.md](api.md)); пользовательская часть — в [user-guide.md](user-guide.md).

Состояние диалога конструктора живёт в Redis, а не в PostgreSQL: ключ
`scenario:dialog:<assistant_id>:<chat_id>`, TTL — 15 минут (`AWAIT_INPUT_TTL_MINUTES`
в `backend/app/modules/scenarios/schemas.py`, хранилище — `state.py`). Запись держит
выбранный сценарий, текущую ноду, флаг ожидания ввода и собранные поля заявки; истёкшая
или испорченная запись означает сброс диалога, и сообщение уходит в базу знаний. Выбор
классификатора кэшируется там же по ключу
`scenario:intent:<assistant_id>:<sha256(текст + набор сценариев)>` на
`SCENARIO_INTENT_CACHE_TTL_SECONDS` (300 секунд), поэтому повторный текст не тратит вызов
модели. Триггерные фразы проверяются до классификатора и без модели
(`backend/app/modules/scenarios/triggers.py`). Каждый шаг маршрутизации пишется в таблицу
`intent_log` (миграция `0004_scenario_builder`): интент (`input`, `button:<id>`,
`trigger:<фраза>`, `fallback`, `none`, `unavailable`), уверенность, сценарий и чат; сбой
записи лога диалог не прерывает.
Собранные контакт или заявка дополнительно снимаются в `scenario_dialog_state` с тем же
TTL, а для нод сбора (`collect_contact`, `collect_lead`) создаётся и ядровая заявка (см.
«Заявка клиента»).

Тот же пайплайн обслуживает тест-чат панели (`POST .../test-chat`), поэтому ответы по базе
знаний в интерфейсе совпадают с ответами бота; разница только в транспорте и в том, что
тест-чат возвращает источники синхронно. Сценарии в тест-чате не исполняются: маршрутизация
конструктора подключена только к обработчику Telegram.

## 7. Формат ошибок и версионирование API

- Все маршруты живут под префиксом `/api/v1` (`API_V1_PREFIX` в `backend/app/main.py`,
  `prefix` у каждого роутера). Несовместимые изменения выпускаются новым префиксом.
- Любая ошибка приходит одним конвертом
  (`backend/app/shared/responses.py`):

  ```json
  {
    "error": {
      "code": "forbidden",
      "message": "Недостаточно прав для этого действия",
      "details": null
    },
    "trace_id": "9f2c1d7e4b6a4c8f9e0d1a2b3c4d5e6f"
  }
  ```

- `trace_id` — 32 hex-символа запроса, совпадает с заголовком `X-Request-ID`. Его создаёт
  `SecurityMiddleware` на каждый HTTP-запрос; тот же `trace_id` пишется в лог
  необработанной ошибки, а при `LOG_FORMAT=json` — в поле `trace_id` строк, записанных в
  контексте HTTP-запроса.
  Необработанное исключение отдаёт `500 internal_error` с сообщением
  «Внутренняя ошибка сервера» без текста исключения; в публичном API `task_status` при
  `failed` возвращает `error.message = "Не удалось получить ответ"` без сохранённого текста
  ошибки (см. [security.md](security.md)).
- `code` — машинный код: `bad_request`, `unauthenticated`, `invalid_refresh_token`,
  `forbidden`, `email_not_confirmed`, `insufficient_scope`, `not_found`, `conflict`,
  `validation_failed`, `rate_limited`, `unsupported_file`, `file_too_large`,
  `file_corrupted`, `documents_limit_reached`, `invalid_bot_token`, `telegram_error`,
  `llm_not_configured`, `llm_provider_error`, `broadcast_rate_limited`, `queue_unavailable`,
  `module_migration_failed`, `bad_gateway`, `internal_error`. Полное соответствие статусов
  и кодов — в `backend/app/core/errors.py` (`STATUS_TO_CODE`) и в [api.md](api.md); коды
  модулей (`module_*`, в том числе `module_integrity_failed`) — в [modules.md](modules.md),
  коды конструктора сценариев (`scenario_*`, `activation_order_mismatch`) — отдельной
  таблицей там же.

## 8. Frontend

Стек: React 19, TypeScript, Vite, TanStack Query v5, React Router v7 (BrowserRouter),
Tailwind CSS v4 (`@tailwindcss/vite`), shadcn/ui (`components.json`: стиль `new-york`,
компоненты в `src/shared/ui`), библиотека анимаций `motion`, уведомления `sonner`,
формы на `react-hook-form` + `zod`.

Структура — FSD:

```
frontend/src/
  app/          Providers, роуты, защищённый маршрут, полноэкранный загрузчик
  pages/        login, register, confirm-email, invite, workspaces, workspace, assistant, not-found
  widgets/      app-shell: каркас панели
  features/     auth, api-access, workspaces, assistants, knowledge, engagement, leads, invites
  entities/     user, workspace, assistant, document, bot-user, broadcast, lead, invite, api-key
  shared/       api (в том числе http-client), ui (ui-kit), hooks, lib, styles
```

`Providers` (`frontend/src/app/providers.tsx`) собирает `QueryClientProvider`,
`AuthProvider`, `BrowserRouter`, `TooltipProvider`, `MotionConfig reducedMotion="user"`
и `Toaster`. Вкладка «API-доступ» (`frontend/src/features/api-access/`) показывает права
ключа бейджами и даёт выбрать `scopes` при создании и перевыпуске; регистрация
неподтверждённого пользователя показывает состояние «Проверьте почту» с повторной
отправкой, а вход — ошибку `email_not_confirmed` с кнопкой повторной отправки. nginx в образе frontend проксирует `/api/` и `/media/avatars/` на
`backend-internal:8000` — уникальный алиас сети `internal` (см.
[deployment.md](deployment.md#сеть-и-трафик)) — и отдаёт `index.html` для любого
маршрута SPA (`frontend/nginx.conf`). Остальные пути `/media/` и `/media` отвечают `404`;
заголовки безопасности nginx задаёт на уровне server (SPA, `/api/`, `/media/avatars/`) и
повторяет в `/assets/`, а заголовки backend скрывает `proxy_hide_header`, чтобы не было
дублей.

## 9. Ограничения MVP

- Токены ботов и ключи Workspace лежат в базе в зашифрованном виде — без
  `ENCRYPTION_KEY` они не читаются (см. [security.md](security.md)).
- Одна коллекция Qdrant на Workspace даёт эффект «шумного соседа»: большая база одного
  ассистента замедляет поиск у остальных ассистентов того же Workspace.
- Аудит-журнал пишется только для приглашений, ключей API, биллинга и модулей: изменений
  ассистентов, базы знаний, сценариев и вовлечения в нём нет, отдельного экрана в панели
  и автоочистки нет. Тарифов и каналов кроме Telegram тоже нет. Квоты конструктора
  сценариев задаются переменными окружения `SCENARIO_*` (`backend/app/core/config.py`) —
  персональных тарифов у проектов пока нет — см. [backlog.md](backlog.md).
- Проект проприетарный: использование без предварительного письменного разрешения правообладателя запрещено — см. [LICENSE](../LICENSE) и [NOTICE](../NOTICE).
