# Модульная система

Пакеты модулей расширяют платформу — разделы панели, API-маршруты, ноды сценариев,
кнопки и задачи бота — без правок ядра. Установка идёт на проект целиком, включение —
отдельным тумблером у каждого ассистента. Первый модуль — «Записи», см.
[modules/booking.md](modules/booking.md).

Документ описывает каркас по коду: `backend/app/core/modules/` (backend),
`frontend/src/modules/` и `frontend/src/features/modules/` (панель), эталонный пакет
`backend/tests/fixtures/modules/demo/`. Смежные документы: [architecture.md](architecture.md),
[api.md](api.md), [security.md](security.md), [testing.md](testing.md).

## 1. Как это устроено

- **Ядро не знает имён модулей.** Оно спрашивает реестр: `app/core/modules/registry.py`
  (`module_store`) хранит всё, что объявили модули (`RegisteredModule`).
- **Модуль — это пакет** с `manifest.json` и точкой входа backend. Каталог источников —
  объединение локальных пакетов (`MODULES_LOCAL_DIR`) и проектов закрытого GitLab
  (`MODULES_GITLAB_*`), см. `app/core/modules/sources.py`.
- **Установка фиксируется на проект** (`installed_modules`, одна строка на пару
  workspace + ключ), **включение — на ассистента** (`assistant_modules`).
  Модели: `app/core/modules/models.py`, миграция ядра `backend/alembic/versions/0009_modules.py`.
- **Данные модуля живут в таблицах с префиксом `<key>_`** (у «Записей» — `booking_*`)
  в общей схеме ядра. Отдельной Postgres-схемы на модуль нет: изоляция — по префиксу
  и собственной таблице версий Alembic.
- **Маршруты монтируются при старте процесса** (`_mount_module_routers` в
  `backend/app/main.py`), а доступность на каждом запросе решает база
  (`app/core/modules/runtime.py`). Скачанная после старта версия начнёт отдавать новые
  маршруты только после перезапуска `backend`.
- **Список частей модуля в панели — в репозитории панели**, а не в скачиваемом пакете:
  `frontend/src/modules/index.ts` перечисляет фронтенд-модули, которые попадают в
  сборку Vite.

## 2. Файлы каркаса

| Файл | Что делает |
|---|---|
| `backend/app/core/modules/manifest.py` | Схема `manifest.json`, проверка `core_api`, безопасные относительные пути |
| `backend/app/core/modules/registry.py` | `ModuleRegistry` (API для автора модуля) и `ModuleStore` (глобальный реестр процесса) |
| `backend/app/core/modules/loader.py` | Импорт пакета в пространство имён `ext_modules.<key>`, поиск локальных и кэшированных пакетов |
| `backend/app/core/modules/sources.py` | Каталог: локальные пакеты и GitLab, скачивание архива тега, кэш, защита от path traversal |
| `backend/app/core/modules/service.py` | Установка/удаление на проект, тумблеры ассистента, каталог с состоянием установки |
| `backend/app/core/modules/router.py` | HTTP-эндпоинты ядра `/modules` и `assistants/{id}/modules` |
| `backend/app/core/modules/migrate.py` | Миграции модулей: свой script dir, таблица версий `alembic_version_<key>` |
| `backend/app/core/modules/runtime.py` | Guard-зависимости маршрутов, исполнители нод, кнопки и сообщения Telegram модуля |
| `backend/app/core/modules/models.py`, `schemas.py` | Таблицы `installed_modules` / `assistant_modules` и схемы API |
| `backend/app/main.py` | Вызывает `ensure_modules_loaded()` и монтирует маршруты модулей |
| `backend/app/workers/main.py` | Добавляет `arq`-функции и cron-задачи модулей в `WorkerSettings` |
| `frontend/src/modules/registry.ts` | Контракт фронтенд-части: вкладки, настройки, ноды сценариев, страницы проекта |
| `frontend/src/modules/index.ts` | Список подключённых фронтенд-модулей |
| `frontend/src/features/modules/` | API, хуки и панели каталога и тумблеров |
| `frontend/src/pages/modules.tsx` | Страница «Модули» проекта |
| `frontend/src/pages/module-page.tsx` | Страница модуля уровня проекта: компонент по ключам из адреса или заглушка |

## 3. Переменные окружения

Все переменные читаются в `app/core/config.py`; относительные пути считаются от
рабочего каталога `backend` (в контейнере — `/app`).

| Переменная | По умолчанию | Назначение |
|---|---|---|
| `MODULES_LOCAL_DIR` | `modules` | Каталог локальных пакетов: подкаталог = пакет модуля |
| `MODULES_GITLAB_URL` | пусто | База GitLab API, например `https://gitlab.example.com` |
| `MODULES_GITLAB_TOKEN` | пусто | Ключ доступа (только чтение), уходит заголовком `PRIVATE-TOKEN` |
| `MODULES_GITLAB_GROUP` | пусто | Группа, каждый проект которой — модуль |
| `MODULES_CACHE_DIR` | `var/modules` | Кэш распакованных артефактов: `<cache>/<key>/<version>/` (с маркером `.archive_sha256`) |
| `MODULES_ARCHIVE_SHA256` | пусто | Эталонные SHA-256 архивов GitLab: CSV записей `key@version=<64 hex>`, например `booking@2.0.0=<hex>`. Обязательна для каждой устанавливаемой GitLab-версии; локальным модулям не нужна |

GitLab считается подключённым, только если заданы все три `MODULES_GITLAB_*`
(`gitlab_configured` в `sources.py`). Без них каталог содержит только локальные пакеты.
Кэш лежит на томе `modules_data` (`/app/var/modules`), он общий у `backend` и `worker`
в `docker-compose.yml` и `docker-compose.prod.yml`. Значения переменных в compose
проброшены (`MODULES_ARCHIVE_SHA256` — в backend и worker в dev-стеке и через
`x-backend-env` в prod-стеке); токен в ответах API и логах не выводится.

`MODULES_ARCHIVE_SHA256` проверяется в `Settings` при старте
(`backend/app/core/config.py`): ключ — `^[a-z][a-z0-9_]{1,63}$`, версия — semver,
хэш — 64 hex-символа; хэш приводится к нижнему регистру, одинаковые дубли схлопываются,
разные хэши для одной пары `key@version` или неверная запись дают `ValueError` и
останавливают запуск. Для GitLab-архива без записи `key@version` установка отвечает
`422 module_integrity_failed` ещё до скачивания; локальный источник (`source = local`)
SHA-256 не требует.

## 4. Формат пакета

```
backend/modules/booking/
  manifest.json          # контракт пакета
  module.py              # точка входа: register(registry)
  models.py              # таблицы модуля (импорт регистрирует их в Base.metadata)
  routes.py              # маршруты панели
  public_routes.py       # маршруты публичного API
  bot.py, scheduled.py   # нода/кнопки Telegram и cron-задачи
  llm_tools.py           # инструменты модели (если модуль их объявляет)
  migrations/
    env.py               # три строки: run_module_env() из ядра
    versions/0001_booking.py
```

### 4.1. `manifest.json`

Проверяется `ModuleManifest` (`app/core/modules/manifest.py`), лишние поля запрещены
(`extra="forbid"`).

| Поле | Обязательное | Правила |
|---|---|---|
| `key` | да | `^[a-z][a-z0-9_]{1,63}$`; совпадает с именем каталога и с ключом GitLab-проекта |
| `name` | да | 1–255 символов, человеческое название |
| `description` | нет | до 1000 символов |
| `version` | да | semver `X.Y.Z` (допускается prerelease); у GitLab обязан совпасть с тегом `vX.Y.Z` |
| `core_api` | нет | версия контракта ядра, по умолчанию `1`; больше `CORE_API_VERSION` — отказ `module_incompatible` |
| `backend` | да | файл Python с `register(registry)`, например `module.py` |
| `migrations` | нет | каталог Alembic модуля |
| `scenario_nodes` | нет | объявленные типы нод: `^[a-z][a-z0-9_]{0,31}$`, без дублей |
| `frontend` | нет | ключ фронтенд-части, `frontend/src/modules/<key>` |
| `permissions` | нет | зарезервировано, ядром сейчас не используется |

Пути `backend` и `migrations` обязаны быть относительными и не выходить за корень пакета
(абсолютные пути, `..` и обратные слеши отклоняются). Версия контракта ядра —
`CORE_API_VERSION = 1`.

### 4.2. Точка входа backend

Ядро импортирует файл `backend` как пакет `ext_modules.<key>` (модули не добавляются в
`sys.path`) и вызывает `register(registry)`. Что можно объявить:

| Метод `ModuleRegistry` | Что даёт |
|---|---|
| `register_panel_router(router)` | Маршруты в карточке ассистента: `/api/v1/workspaces/{workspace_id}/assistants/{assistant_id}/modules/<key>/...` |
| `register_workspace_router(router)` | Маршруты уровня проекта: `/api/v1/workspaces/{workspace_id}/modules/<key>/...` |
| `register_public_router(router)` | Публичный API: `/api/v1/public/modules/<key>/...`, авторизация ключом ассистента с правом (`scope`) `modules`; без него — `403 insufficient_scope` |
| `register_scenario_node(node_type, schema=, execute=)` | Тип ноды сценария; `node_type` обязан быть объявлен в `manifest.scenario_nodes`, `message` принадлежит ядру |
| `register_telegram_callback(prefix, handler)` | Кнопки Telegram с данными `mod:<key>:<prefix>:<payload>` (пустой `prefix` — `mod:<key>:<payload>`); `handler(context, payload)` получает остаток данных и возвращает `True`, если обработал |
| `register_telegram_message_handler(handler)` | Входящие сообщения (текст, контакт) до RAG-пайплайна; `handler(context, message)` возвращает `True`, если модуль забрал сообщение |
| `register_arq_function(function)` | Задача `arq` в `WorkerSettings.functions` |
| `register_cron_job(job)` | Периодическая задача `arq.cron(...)` в `WorkerSettings.cron_jobs` |
| `register_install_hook(hook)` | `hook(context)` после миграций при установке/обновлении; в контексте сессия, проект, версия и предыдущая версия |
| `register_prompt_hint(text)` | Строка-подсказка модуля в системный промпт ассистента; попадает отдельным разделом, когда модуль установлен на проект и включён у ассистента |
| `register_llm_tool(spec, handler)` | Инструмент модели (tool-calling) и его обработчик; предлагается модели только у установленного на проект и включённого у ассистента модуля — раздел 4.3 |

Подсказка модуля идёт отдельным разделом «Подсказки модулей, включённых у ассистента» —
после политики диалога, инструкций владельца и правил ответа, перед контекстом базы знаний:
она не отменяет их, а уточняет сценарии модуля. «Записи» объявляют, что запись на время ведёт
сам консультант инструментами модуля — смотрит свободные окна, удерживает слот и выдаёт
реквизиты, — а подтверждение приходит после проверки чека, администратор в записи не
участвует. Пробелы и переводы строк в подсказке схлопываются; без включённого у ассистента
модуля подсказка в промпт не попадает.

Таблицы модуля обязаны импортироваться в точке входа (так модель попадает в
`Base.metadata` ядра) — в «Записях» это `from .models import ...  # noqa: F401`.

Хук ноды возвращает `NodeExecution`: `text` — что показать, `buttons` — кнопки сценария
(ядро маркирует их `scn:<id>`), `direct_buttons` — кнопки модуля с готовыми
`callback_data`, `action` — действие ядра (`none`, `handoff`, `collect_lead`,
`collect_contact`). `None` вместо результата означает «нода ведёт себя как обычная
текстовая».

### 4.3. Инструменты модели

Модуль объявляет инструменты модели методом `register_llm_tool(spec, handler)`; ядро отдаёт их
модели в свободном диалоге рядом с ядровым `create_lead` и имён модулей не знает.

- `spec` — словарь формата OpenAI-tools:
  `{"type": "function", "function": {"name", "description", "parameters"}}`. Описания и
  аргументы пишутся на русском: их читает модель. Спецификация без `function.name` отклоняется
  (`ModuleIncompatibleError`), повтор имени внутри одного модуля — тоже.
- `handler(context, arguments)` — асинхронная функция. `context` — `LLMToolContext`
  (`app/core/modules/runtime.py`): `session`, `assistant`, `workspace`, `channel`,
  `external_user_id`, `conversation_id`, `bot_user_id`; `arguments` — аргументы вызова от
  модели. Обработчик возвращает словарь.
- **Порядок и доступность.** `runtime.llm_tools(session, assistant)` собирает инструменты
  модулей, установленных на проект и включённых у ассистента (тот же фильтр, что у подсказок
  промпта), в порядке ключа модуля — набор стабилен между запросами. Одноимённый инструмент двух
  модулей достаётся первому по ключу (предупреждение в лог): ядро ищет обработчик по имени
  функции. Выключенный у ассистента модуль не предлагает ни инструментов, ни подсказки.
- **Вызов и результат.** Пайплайн (`app/modules/chat/pipeline.py`) собирает список
  `[create_lead] + инструменты модулей`, выполняет вызовы по порядку и возвращает результат
  модели сообщением роли `tool` с `tool_call_id`; затем модель вызывается снова — не больше
  трёх шагов (`TOOL_MAX_STEPS`). Текстом ответа клиенту становится последний шаг без вызовов.
  `ToolCall.id` приходит от провайдера, а если его нет, пайплайн подставляет свой стабильный.
- **Формат результата.** Инструмент отвечает словарём для модели. Поле `reply`
  (`LLM_TOOL_CLIENT_REPLY_KEY`) — готовая фраза клиенту о фактическом состоянии: ядро само её
  клиенту не отправляет, а подставляет, когда гард вырезал из ответа модели обещания. Служебные
  поля (идентификаторы записей, ISO-время, суммы) нужны модели для следующего шага; клиенту
  сырые ответы инструментов не пересылаются.
- **Признак выполненного действия.** Поле `committed` (`LLM_TOOL_COMMITTED_KEY`) — `true`,
  когда инструмент действительно выполнил действие: занял время, создал запись или подтвердил,
  что запись существует. Читающий инструмент этот ключ не ставит, ошибка — тоже. Для гарда
  ответа это граница между правдой и выдумкой: пока ход не получил `committed`, текст модели
  «окно удержано», «время ваше», «вы записаны» вырезается, потому что свободные окна — ещё не
  занятое время. «Записи» ставят его в `booking_hold` и в `booking_status` при активной записи;
  `booking_free_slots` — нет.
- **Ошибки.** Исключение обработчика, таймаут (`TOOL_TIMEOUT_SECONDS` = 20 с), ответ не словарём
  и неизвестное имя инструмента возвращают модели структуру
  `{"error": {"code", "message"}}` с кодами `tool_failed`, `tool_timeout`, `unknown_tool` и
  пишутся в лог как `warning`. Пайплайн при этом не обрывается, остальные инструменты остаются
  доступны, а запись не создаётся и не подтверждается: что сказать клиенту, решает модель под
  POLICY, а её текст проверяет гард. Два таких сбоя подряд в одном ходе
  (`TOOL_FAILURES_BEFORE_ESCALATION`) заканчивают ход эскалацией: администраторам — карточка с
  причиной `tool_failure`, клиенту — честный текст вместо ответа модели; типизированный отказ
  модуля (`slot_unavailable`, `no_slots`) сбоем не считается. Подробно —
  [architecture.md](architecture.md#6-поток-обработки-сообщения-telegram).

«Записи» объявляют так `booking_free_slots`, `booking_hold` и `booking_status` — см.
[modules/booking.md](modules/booking.md).

### 4.4. Миграции модуля

- Пакет везёт свой каталог Alembic; `env.py` модуля — три строки, вызывающие
  `app.core.modules.migrate.run_module_env()`.
- У каждого модуля своя таблица версий `alembic_version_<key>`: откат ядра не задевает
  схемы модулей.
- Применение через `apply_module_migrations_async` сериализуется по `module_key`: на
  SQLite — `asyncio.Lock` процесса, на PostgreSQL — `pg_advisory_lock` на отдельном
  соединении с `lock_timeout` 30 с (`MIGRATION_LOCK_TIMEOUT_SECONDS`). Ключ блокировки
  выводится из `module_key` (`sha256`, первые 8 байт), поэтому параллельные установки
  одного модуля ждут друг друга, а разные модули не блокируются.
- Ошибка миграции поднимается как `ModuleMigrationError` с кодом
  `module_migration_failed` (`500`) и текстом «Не удалось применить миграции модуля
  «key»: …»; если не удалось дождаться блокировки за 30 секунд — статус `503` и текст
  «Не удалось дождаться блокировки миграций модуля «key» за 30 с: повторите установку
  позже».
- Миграции применяются программно при установке и обновлении, командой
  `python -m app.core.modules.migrate` и целью `make migrate` — см. раздел 8.
  Установка и обновление из панели идут через `apply_module_migrations_async`; CLI
  применяет пакеты последовательно в одном процессе.
- Каталог миграций нового пакета появляется на диске раньше, чем его версия в базе:
  `python -m app.core.modules.migrate` применяет миграции всех известных пакетов.

### 4.5. Фронтенд-часть

Скачиваемый пакет фронтенд не содержит: `frontend` в манифесте — ключ фронтенд-части,
API отдаёт его в карточках каталога и ассистента, а панель ищет часть в своей сборке по
ключу модуля. Модуль подключается одной строкой в `frontend/src/modules/index.ts`;
контракт — `FrontendModule` в `modules/registry.ts`:

- `icon` — необязательная иконка модуля в навигации панели (`LucideIcon`); без неё ядро
  рисует `Puzzle`;
- `assistantTabs` — вкладка карточки ассистента (`ModuleAssistantTabProps`:
  `workspaceId`, `assistantId`, `canEdit`);
- `assistantSettings` — секция настроек во вкладке «Модули» ассистента
  (`ModuleAssistantSettingsProps`, включая `settings` и `onSave`);
- `scenarioNodes` — нода в палитре конструктора: компонент холста, `createData`, редактор
  данных и подпись в палитре;
- `workspacePages` — страницы уровня проекта (`ModuleWorkspacePage`: `id`, `label`, `path`,
  `component`). Модуль объявляет путь с подстановкой `:workspaceId` (в «Записях» —
  `/workspaces/:workspaceId/m/booking/calendar`), а панель открывает страницу маршрутом
  `/workspaces/:workspaceId/m/:moduleKey/:pageKey` (`frontend/src/app/routes.tsx`);
  `pageKey` — это `id` страницы. Рендерит страницу
  `frontend/src/pages/module-page.tsx`: модуль не установлен на проект или страницы нет в
  сборке — заглушка «Страница модуля недоступна» со ссылкой на каталог модулей, в адресе
  нет ключей — «Страница модуля не найдена».

Видимость решают данные API: вкладки — только у ассистентов с включённым модулем
(`frontend/src/pages/assistant.tsx`, `enabledModuleKeys`), ноды и страницы проекта — у
проектов, где модуль установлен (`frontend/src/pages/scenario.tsx`, статус `installed`;
`collectModuleNavigation`). Пересечения с вкладками и нодами ядра отсекаются
(`collectAssistantTabs`, `collectScenarioNodes`).

Модуль попадает в группу «Модули» боковой панели, когда выполнены три условия: он
установлен на проект (статус `installed`), есть в сборке панели и объявил хотя бы одну
страницу в `workspacePages`. Пункты группы собирает
`frontend/src/widgets/app-shell/app-sidebar.tsx` (`collectModuleNavigation`,
`workspacePageHref`), имя пункта берётся из карточки модуля в API, адрес — подстановкой
`:workspaceId` в `path` страницы. Если установленных модулей нет, группа показывает пункт
«Подключить модуль» со ссылкой на каталог.

Навигация панели разбита на группы «Основное», «Модули» и «Системные»; в «Системных» —
«Каталог модулей» и «Админ-панель» у super-admin. Свёрнутость групп запоминается в
`localStorage` под ключом `assistant-platform:nav-sections`, раскрытие самого модуля —
ключом `module:<key>` (`frontend/src/widgets/app-shell/use-nav-sections.ts`). Открытая
страница модуля держит группу и свой пункт раскрытыми, даже если их свернули раньше.

Вкладки карточки ассистента показывает `frontend/src/pages/assistant-tabs.tsx`: основные
всегда видны («Настройки», «Сценарии», «База знаний», «Пользователи», «Рассылки»),
вкладки включённых модулей — в меню «Модули ▾» вместе с пунктом «Настройка модулей»,
служебные («API-доступ», «Журнал запросов», «Тест», «Реактивация») — в меню «Ещё ▾».
У редактора нет «Пользователей», «Рассылок» и «API-доступа». Горизонтального скролла нет,
значения вкладок в адресе (`?tab=`) прежние, включая `modules`; активная вкладка из меню
подписана на кнопке этого меню.

## 5. Жизненный цикл

1. **Каталог.** `GET /modules` собирает источники: локальные пакеты и проекты GitLab.
   Каждый проект группы обязан содержать `manifest.json` в корне; версии — git-теги
   `vX.Y.Z`, для карточки берётся последняя. Локальный пакет приоритетнее GitLab-версии
   при совпадении ключа. Проект без тегов `vX.Y.Z` и проект с нечитаемым манифестом в
   каталог не попадают (предупреждение в лог), а манифест, чья версия не совпала с тегом,
   обрывает сборку каталога ошибкой `module_incompatible` — такой проект группы нужно
   исправить.
2. **Установка на проект.** `POST .../modules/{key}/install`:
   `resolve_entry` (каталог и версия) → `download_artifact` (для GitLab — архив тега по
   `PRIVATE-TOKEN`; обязательна запись `MODULES_ARCHIVE_SHA256` для `key@version`, sha256
   архива сверяется до распаковки, манифест из архива — с каталогом по `key` и `version`,
   в кэш пишется маркер `.archive_sha256`; попадание в кэш засчитывается только при
   совпадении маркера с ожидаемым, иначе версия перекачивается и проверяется заново) →
   проверка манифеста и `core_api` → строка `installed_modules` со статусом `installing`
   → импорт пакета и `register(registry)` → миграции модуля → хук установки → статус
   `installed`, `installed_at`. Повтор той же версии идемпотентен; после `failed`
   установка повторяется.
3. **Проверка целостности.** Нарушение на шаге скачивания (нет эталонного хэша,
   несовпадение sha256 архива, несовпадение манифеста из архива) даёт `422
   module_integrity_failed` с `details` (`key`, `version` и при наличии
   `expected_sha256`/`actual_sha256` или `manifest_key`/`manifest_version`). Без записи в
   `MODULES_ARCHIVE_SHA256` скачивание не начинается; при несовпадении sha256 или манифеста
   временный каталог и каталог версии в кэше удаляются. `source = local` проверку SHA-256
   не требует.
4. **Включение у ассистента.** `PUT .../assistants/{assistant_id}/modules/{key}` пишет
   строку `assistant_modules` (тумблер `enabled` и JSON `settings`). Модуль без строки
   считается выключенным. Вкладка «Модули» ассистента показывает установленные на проект
   модули, статус тумблера и — если модуль объявил `assistantSettings` — секцию настроек.
5. **Выключение.** Тумблер в `false`: маршруты модуля у этого ассистента отдают
   `404 module_disabled`, ноды не исполняются, кнопки и сообщения модуля не обрабатываются.
   Строка `assistant_modules` и таблицы модуля остаются.
6. **Удаление с проекта.** `DELETE .../modules/{key}` переводит строку в статус
   `uninstalled`: маршруты и ноды недоступны (`409 module_not_installed`), а данные
   модуля (слоты, заявки и т. п.) сохраняются. Повторная установка данные увидит.

Статусы установки (`ModuleStatus`): `installing`, `installed`, `failed`, `uninstalled`.
Ошибка на этапе после перевода в `installing` (импорт, миграции, хук) сохраняется в
`installed_modules.error` (до 500 символов) со статусом `failed`, а карточка каталога
показывает кнопку «Повторить установку». Ошибка миграций приходит с кодом
`module_migration_failed` (`500`, а при таймауте блокировки — `503`) и понятным текстом
в `error`; повторная установка после `failed` допустима и запускает шаги заново.
Ошибки до этой точки (каталог, скачивание, `module_integrity_failed`, несовместимый
манифест) строку `installed_modules` не меняют.

Обновление версии — та же установка с новой версией: миграции модуля применяются до
`head`, затем вызывается хук установки с `previous_version`. Маршруты новой версии
заработают после перезапуска `backend`; уже зарегистрированные в процессе ноды, кнопки и
cron-задачи доступны сразу.

## 6. API ядра

Префикс — `/api/v1/workspaces/{workspace_id}`; тег — `modules`, реализация —
`app/core/modules/router.py`.

| Метод и путь | Доступ | Тело | Ответ |
|---|---|---|---|
| `GET /modules` | участник проекта | — (пагинация) | `list[ModuleCatalogRead]` |
| `POST /modules/{key}/install` | владелец, админ | `{"version": "1.0.0"}` (необязательно) | `ModuleCatalogRead` |
| `DELETE /modules/{key}` | владелец, админ | — | `ModuleCatalogRead` со статусом `uninstalled` |
| `GET /assistants/{assistant_id}/modules` | участник проекта | — (пагинация) | `list[AssistantModuleRead]` |
| `PUT /assistants/{assistant_id}/modules/{key}` | владелец, админ | `{"enabled": true, "settings": {}}` | `AssistantModuleRead` |

`ModuleCatalogRead`: `key`, `name`, `description`, `source` (`local`/`gitlab`),
`available_version`, `core_api`, `frontend`, `scenario_nodes`, `installed` — вложенный
`{version, status, error, installed_at, updated_at}` или `null`.
`AssistantModuleRead`: `key`, `name`, `enabled`, `settings`, `frontend`, `scenario_nodes`.

`GET /modules` и `GET .../assistants/{assistant_id}/modules` принимают `page` и
`page_size` (по умолчанию 100, максимум 200) и отдают массив текущей страницы без общего
числа (`backend/app/shared/pagination.py`). Каталог собирается из источников целиком и
затем режется; список модулей ассистента фильтруется и сортируется в `assistant_modules`
до нарезки.

```bash
# каталог: источник, версия в каталоге и состояние установки
curl -s http://localhost:8000/api/v1/workspaces/$WORKSPACE_ID/modules \
  -H "Authorization: Bearer $TOKEN"

# установка последней версии и включение у бота
curl -s -X POST http://localhost:8000/api/v1/workspaces/$WORKSPACE_ID/modules/booking/install \
  -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' -d '{}'
curl -s -X PUT \
  http://localhost:8000/api/v1/workspaces/$WORKSPACE_ID/assistants/$ASSISTANT_ID/modules/booking \
  -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -d '{"enabled": true}'
```

### 6.1. Коды ошибок

Ошибки в общем конверте `{"error": {"code", "message", "details"}, "trace_id": "..."}`
(`app/shared/responses.py`), исключения — `app/core/errors.py`; `trace_id` совпадает с
заголовком `X-Request-ID` ответа.

| `code` | HTTP | Когда |
|---|---|---|
| `module_not_found` | 404 | Ключа или запрошенной версии нет в каталоге источников |
| `module_access_denied` | 403 | GitLab отклонил ключ (401/403) |
| `module_source_unavailable` | 502 | Сеть, таймаут или 5xx GitLab |
| `module_integrity_failed` | 422 | Архив GitLab не прошёл проверку целостности: нет записи в `MODULES_ARCHIVE_SHA256`, не совпал sha256 архива или манифест из архива не совпал с каталогом (`details` — `key`, `version` и хэши/манифест) |
| `module_migration_failed` | 500 (503 при таймауте блокировки) | Миграции модуля не применились или не дождались блокировки: установка переводит строку в `failed` с текстом в `error`, повторная установка допустима |
| `module_incompatible` | 422 | Манифест не прошёл проверку, требует новый `core_api`, версия не равна тегу, архив с недопустимыми путями |
| `module_not_installed` | 409 | Модуль не установлен на проект (в том числе после удаления) |
| `module_disabled` | 404 | Модуль выключен у ассистента — маршруты и ноды скрыты |
| `insufficient_scope` | 403 | У ключа API нет права `modules` на публичный маршрут модуля (`details.required_scope = "modules"`) |
| `forbidden` | 403 | Недостаточно прав (редактор пытается установить, удалить или переключить) |
| `validation_failed` | 422 | Некорректное тело запроса |

## 7. Права

| Действие | Владелец, админ (`Role.OWNER`, `Role.ADMIN`) | Редактор (`Role.EDITOR`) |
|---|---|---|
| Смотреть каталог и модули ассистента | да | да |
| Установить, обновить, удалить модуль | да | `403 forbidden` |
| Включить/выключить модуль у ассистента, править `settings` | да | `403 forbidden` |
| Заходить в маршруты модуля | по правилам самого модуля | по правилам самого модуля |

Роли и зависимости — `app/core/rbac.py` (`WorkspaceMember`, `WorkspaceAdmin`).
Super-admin получает эффективную роль `owner` в любом проекте. Вкладки панели получают
`canEdit = workspace.role !== 'editor'`.

## 8. Применение миграций

| Способ | Когда |
|---|---|
| Установка/обновление из панели | Ядро вызывает `apply_module_migrations_async` до хука установки; применение сериализуется по `module_key` (`asyncio.Lock` на SQLite, `pg_advisory_lock` с `lock_timeout` 30 с на PostgreSQL) |
| `make migrate` | Локальная разработка: `alembic upgrade head` ядра, затем `python -m app.core.modules.migrate` |
| `cd backend && uv run python -m app.core.modules.migrate` | Применяет миграции всех пакетов (локальных и из кэша) последовательно в одном процессе, печатает `Модуль <key> <version>: миграции применены` |

В продакшене сервис `migrate` в `docker-compose.prod.yml` выполняет только
`alembic upgrade head` — миграции ядра. Миграции модулей он не применяет: командой по
умолчанию модульный раннер не вызывается. Рабочие варианты:

- штатный: установить или обновить модуль из вкладки «Модули» — миграции применит ядро;
- вручную в контейнере `backend` (видны и локальные пакеты, и кэш — том `modules_data`
  примонтирован как `/app/var/modules`):

```bash
docker compose -f docker-compose.prod.yml exec backend python -m app.core.modules.migrate
```

- разово сервисом `migrate` с переопределением команды: образ содержит локальные пакеты,
  но тома `modules_data` у сервиса нет, поэтому версии из кэша GitLab он не увидит:

```bash
docker compose -f docker-compose.prod.yml run --rm migrate python -m app.core.modules.migrate
```

Команда идемпотентна: повторный запуск ничего не меняет, версии фиксируются в
`alembic_version_<key>`.

## 9. Что стоит знать при эксплуатации

- **Локальный каталог в образе.** `MODULES_LOCAL_DIR=modules` считается от `/app`;
  `backend/Dockerfile` копирует пакеты (`COPY modules ./modules`). Обновление локального
  пакета требует пересборки образов `backend` и `worker` — иначе останется старая копия в
  образе, даже если перезапустить контейнеры.
- **Кэш и маркер `.archive_sha256`.** `MODULES_CACHE_DIR/<key>/<version>/` переиспользуется,
  если в нём есть манифест и маркер `.archive_sha256` совпадает с записью
  `MODULES_ARCHIVE_SHA256` для этой версии; без маркера, с неверным маркером или после
  смены ожидаемого хэша каталог версии удаляется и архив перекачивается с проверкой.
  Маркер — не подпись, а отметка о проверенном sha256 архива. При старте
  `loader.discover_cached_modules` ищет версии по `manifest.json` и маркер отдельно не
  сверяет: уже лежащий в кэше каталог загрузится без повторной проверки (известное
  ограничение). Обновление `MODULES_ARCHIVE_SHA256` в окружении требует перезапуска
  `backend` и `worker`, потому что `Settings` кэшируется процессом.
- **Новая версия без рестарта.** Маршруты модуля монтируются один раз при старте; при
  обновлении кода модуля перезапустите `backend` (и `worker`, если менялись cron-задачи).
- **Фронтенд-часть не скачивается.** Обновление панели — пересборка фронтенда проекта.
- **Права в GitLab.** Ключ нужен только на чтение (`read_api`/`read_repository`),
  хранить его следует в секретах; в API он только маскируется.
- **Публичные маршруты и права ключа.** Публичные маршруты модуля требуют у ключа
  ассистента scope `modules` (без него — `403 insufficient_scope`), установленный на
  проект и включённый у ассистента модуль и отдельный rate limit по ключу.
