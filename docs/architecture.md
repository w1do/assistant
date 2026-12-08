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
| `backend` | HTTP API на FastAPI (версия приложения `0.3.0`, `backend/app/main.py`): панель управления, вебхук Telegram, тест-чат, раздача `/media` |
| `worker` | Воркер arq на Redis: письма, индексация документов, обработка обновлений Telegram, тегирование, рассылки, реактивация, очистка токенов |
| `frontend` | SPA на React 19 + TypeScript + Vite; nginx в образе отдаёт статику и проксирует `/api` и `/media` на backend |
| PostgreSQL 16 | Пользователи, Workspace, участники, приглашения, ассистенты, документы, диалоги, пользователи бота, рассылки, сессии |
| Redis 7 | Очередь arq, кэш, счётчики rate limit, состояние диалогов конструктора сценариев |
| Qdrant | Векторное хранилище фрагментов базы знаний |
| `media_data` | Тома с аватарами ассистентов и файлами документов (`MEDIA_ROOT`, раздаётся по `/media`) |

```
        Telegram Bot API                 Браузер (панель)
              │ webhook                        │ /api, /media
              ▼                                ▼
        ┌───────────────────────────────────────────┐
        │  backend (FastAPI)  ── /api/v1, /media    │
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
логи не попадает.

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
    main.py                  сборка FastAPI: роутеры, CORS, /media, /api/v1/health
    cli.py                   команды: python -m app.cli seed-superadmin
    core/                    config.py, db.py, security.py, crypto.py, errors.py,
                             rbac.py, rate_limit.py, queue.py, logging.py
    shared/                  responses.py, pagination.py, enums.py, models.py, time.py,
                             unit_of_work.py, cache.py, email/, llm/, vector/
    modules/
      auth/                  регистрация, вход, refresh, выход, подтверждение email
      users/                 пользователи платформы
      workspaces/            Workspace, участники, приглашения
      assistants/            ассистенты, токен бота, webhook, аватар
      knowledge/             документы, парсеры, чанкинг, индексация
      chat/                  RAG-пайплайн, история, эскалация, тест-чат
      telegram/              вебхук, обработчик обновлений, клиент Bot API
      engagement/            пользователи бота, теги, рассылки, реактивация
      scenarios/             конструктор ответов: граф, версии, активации, движок,
                             классификатор интентов, AI-генерация черновиков
      leads/                 заявки клиентов: создание, доставка карточки админам,
                             решение по кнопкам и из панели, повторная отправка
    workers/                 WorkerSettings, задачи и имена задач arq
  alembic/versions/          0001_initial, 0002_assistants_knowledge, 0003_dialogues_engagement,
                             0004_scenario_builder, 0005_scenario_limits, 0006_scenario_triggers,
                             0007_channels_billing_public_api, 0008_billing_hardening,
                             0009_modules, 0010_leads
  tests/                     pytest, SQLite в памяти, фейки внешних сервисов
```

Сквозные правила:

- Транзакции — через `UnitOfWork` (`backend/app/shared/unit_of_work.py`): коммит на
  выходе из контекста, откат при исключении.
- Ошибки — доменные исключения из `backend/app/core/errors.py`; обработчики
  регистрируются один раз в `register_exception_handlers`.
- Списочные маршруты принимают `page` и `page_size` (`backend/app/shared/pagination.py`,
  по умолчанию 100, максимум 200) и отдают список элементов страницы.
- Внешние сервисы спрятаны за протоколами и фабриками-зависимостями
  (`app/shared/vector/deps.py`, `app/shared/llm/deps.py`,
  `app/modules/telegram/deps.py`) — в тестах они подменяются.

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
  `EMBEDDING_DIM` (по умолчанию 1536) и метрикой `Distance.COSINE`.
- Payload каждого фрагмента: `assistant_id`, `workspace_id`, `document_id`, `filename`,
  `file_type`, `uploaded_at`, `page`, `chunk_index`, `text`. По `assistant_id` и
  `document_id` построены индексы payload.
- Поиск всегда фильтруется по `assistant_id`, поэтому ассистенты одного Workspace не
  видят базу знаний друг друга. Изоляция между клиентами — на уровне Workspace и её ролей.
- Удаление документа удаляет его точки фильтром по `document_id`, удаление ассистента —
  по `assistant_id`, удаление Workspace — всю коллекцию (`delete_collection`).
- Если коллекции нет, поиск возвращает пустой список: новый ассистент без документов
  отвечает без опоры на базу и не падает.

## 5. Ключи LLM

Резолвер — `resolve_llm_credentials` / `resolve_llm_api_key` в
`backend/app/shared/llm/resolver.py`.

1. Ключ Workspace (`Workspace.llm_api_key_encrypted`, хранится зашифрованным).
2. Глобальный `OPENCODE_GO_API_KEY` из окружения.
3. Если нет ни одного — `LLMNotConfiguredError`: пользователь получает нейтральный ответ,
   администраторы — эскалацию, в тест-чате ответ помечается `escalated=true`.

Адрес шлюза обязателен: без `OPENCODE_GO_BASE_URL` резолвер сразу возвращает
`LLMNotConfiguredError`. Модели задаются переменными `LLM_CHAT_MODEL`,
`LLM_EMBEDDING_MODEL`, `LLM_TAGGING_MODEL`. Автотегирование всегда идёт глобальным
ключом и моделью `LLM_TAGGING_MODEL` (`backend/app/workers/tasks.py`, `tag_bot_user`).

Инструменты модели. Протокол `ChatModel` (`backend/app/shared/llm/base.py`) объявляет два
метода: `chat` — прежний путь строкой (классификатор, тегирование, генерация текста) и
`chat_with_tools` — ответ `ChatResult` с текстом и вызовами `ToolCall`. Реализация в
`backend/app/shared/llm/client.py` отправляет `tools` и `tool_choice: "auto"` в
`/chat/completions`; аргументы инструмента разбираются из JSON, битые аргументы дают пустой
словарь и предупреждение в лог, ответ модели при этом не теряется. Сейчас модели разрешён
один инструмент — `create_lead` (см. раздел 6).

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
   возвращается сразу. Без Redis задача не ставится, ответ всё равно `{"ok": true}`.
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
8. **RAG-поиск.** `ChatPipeline.answer` (`backend/app/modules/chat/pipeline.py`):
   запрос эмбеддится, в Qdrant ищутся `RAG_TOP_K` ближайших фрагментов с фильтром по
   `assistant_id`.
9. **Генерация.** Фрагменты со score ниже `SCORE_THRESHOLD` (0.55) отбрасываются. Если
   результаты есть, но релевантных нет — включается fallback: модель отвечает по смыслу
   вопроса, опираясь на ближайшие фрагменты, без упоминания базы знаний, неуверенности и
   администратора; отдельной оговорки к ответу не добавляется. Промпт собирает
   `build_system_prompt` из личности ассистента, контекста и правил ответа (при доступной
   сессии — ещё и правила заявок), затем идут история и вопрос. Модель вызывается через
   `chat_with_tools` с инструментом `create_lead`; без сессии в пайплайне инструмент не
   предлагается и работает простой `chat`.
10. **Ответ и эскалация.** Ответ отправляется в чат через Bot API и сохраняется вместе с
    источниками, флагами `is_fallback` и `is_escalation`. Эскалация срабатывает на просьбу
    о живом человеке (маркеры в `escalation.py`), на отсутствие ключа LLM, на сбой
    пайплайна и на передачу диалога сценарием: администраторы бота получают сообщение от
    самого бота, повтор по одному пользователю подавляется на
    `ESCALATION_COOLDOWN_SECONDS` (600 секунд). Заявки через эскалацию не идут — у них свой
    дедуп, см. «Заявка клиента».
11. **Тегирование.** После каждого `TAGGING_EVERY_MESSAGES`-го сообщения (5) ставится
    задача `tag_bot_user`, не чаще раза в `TAGGING_COOLDOWN_SECONDS` (3600 секунд).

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
   комментарий, источник и дополнительные поля; для новой заявки — кнопки «✅ Подтвердить»
   и «❌ Отклонить» (`callback_data = lead:appr:<uuid>` / `lead:decl:<uuid>`). Итог пишется
   в `delivery_status` (`delivered`, `partial`, `failed`, `no_admins`), `delivered_count`,
   `delivery_errors` (список `{"chat_id", "error"}`) и `delivered_at`. Исключение наружу не
   поднимается: сбой логируется как `warning` и остаётся в заявке, повтор — из панели.
5. **Текст клиенту.** Ответ строится по факту доставки: `delivered` или `partial` —
   «Заявка передана администратору…»; иначе — «Заявку сохранил, но не смог сразу уведомить
   администратора…». Если модель написала о передаче, не вызвав инструмент, guard
   `chat/lead_guard.py` вырезает такие предложения и пишет в лог
   `lead_claim_without_action`; пустой после вырезания ответ заменяется просьбой уточнить
   данные. Такой же guard правит последнюю часть ответа сценария, когда заявка создана, но
   карточка не дошла (`telegram/delivery.py::correct_lead_claim`).
6. **Решение.** Кнопки карточки обрабатывает `leads/service.py::handle_callback` из
   `telegram/handler.py`: решает только администратор из `assistant.admin_ids`, повторное
   нажатие ничего не меняет, карточка правится на месте (кнопки снимаются), клиенту в
   Telegram уходит итог, в заявке остаются `status` и `decided_by`.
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
    }
  }
  ```

- `code` — машинный код: `bad_request`, `unauthenticated`, `invalid_refresh_token`,
  `forbidden`, `not_found`, `conflict`, `validation_failed`, `rate_limited`,
  `unsupported_file`, `file_too_large`, `file_corrupted`, `documents_limit_reached`,
  `invalid_bot_token`, `telegram_error`, `llm_not_configured`, `llm_provider_error`,
  `broadcast_rate_limited`, `bad_gateway`, `internal_error`.
  Полное соответствие статусов и кодов — в `backend/app/core/errors.py`
  (`STATUS_TO_CODE`) и в [api.md](api.md); коды конструктора сценариев (`scenario_*`,
  `activation_order_mismatch`) собраны там отдельной таблицей.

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
  features/     auth, workspaces, assistants, knowledge, engagement, leads, invites
  entities/     user, workspace, assistant, document, bot-user, broadcast, lead, invite
  shared/       api (в том числе http-client), ui (ui-kit), hooks, lib, styles
```

`Providers` (`frontend/src/app/providers.tsx`) собирает `QueryClientProvider`,
`AuthProvider`, `BrowserRouter`, `TooltipProvider`, `MotionConfig reducedMotion="user"`
и `Toaster`. nginx в образе frontend проксирует `/api/` и `/media/` на `backend:8000` и
отдаёт `index.html` для любого маршрута SPA (`frontend/nginx.conf`).

## 9. Ограничения MVP

- Токены ботов и ключи Workspace лежат в базе в зашифрованном виде — без
  `ENCRYPTION_KEY` они не читаются (см. [security.md](security.md)).
- Одна коллекция Qdrant на Workspace даёт эффект «шумного соседа»: большая база одного
  ассистента замедляет поиск у остальных ассистентов того же Workspace.
- Аудит-лога, тарифов и каналов кроме Telegram нет. Квоты конструктора сценариев задаются
  переменными окружения `SCENARIO_*` (`backend/app/core/config.py`) — персональных тарифов
  у проектов пока нет — см. [backlog.md](backlog.md).
- Проект проприетарный: использование без предварительного письменного разрешения правообладателя запрещено — см. [LICENSE](../LICENSE) и [NOTICE](../NOTICE).
