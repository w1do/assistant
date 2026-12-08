# AGENTS.md — правила работы агентов

Проект: мультитенантная платформа Telegram AI-ассистентов (`assistent`). Проект — это
Workspace, внутри него ассистенты-боты с базой знаний, сценариями и модулями.

- `backend/` — FastAPI, SQLAlchemy 2 (async), Alembic, arq; Python 3.12, `uv`.
- `frontend/` — React 19, TypeScript, Vite, TanStack Query, React Router, Tailwind,
  FSD-структура (`app`, `pages`, `widgets`, `features`, `entities`, `shared`, `modules`).
- `docs/` — документация по факту кода; `openspec/changes/<change>/` — proposal, design,
  tasks и spec deltas.

Перед работой прочитайте [docs/architecture.md](docs/architecture.md) (слои и поток
сообщения), [docs/testing.md](docs/testing.md) (тесты и проверки),
[docs/modules.md](docs/modules.md) (модульная система). Задачи и спеки ведутся в
`openspec/`; пункты `tasks.md` отмечаются только по факту реализации.

## Общие правила

1. **Факты — из репозитория.** Не выдумывайте маршруты, флаги, ENV и поведение:
   проверяйте по коду и конфигурации. Расхождение спеки и кода — сообщайте, а не
   додумывайте.
2. **Русский язык.** Комментарии, докстринги, тексты интерфейса и сообщений бота — на
   русском. Термины API и имена полей — латиницей в backticks.
3. **Не трогайте чужие правки.** Перед изменением проверьте `git status`: файлы с
   незакоммиченными изменениями (например `README.md`, `.env.example`,
   `docker-compose*.yml`, `docs/deployment.md`) правятся только по прямой просьбе.
4. **Малые изменения.** Одна задача — один связный набор правок; не переформатируйте
   файлы целиком и не переименовывайте без причины.
5. **Секреты** — только в `.env` (вне git) и в секретах деплоя. Токены, ключи LLM и
   пароли в логи, тесты и документацию не попадают.

## Backend: слои и сквозные правила

Каждый доменный модуль в `backend/app/modules/<домен>/` повторяет схему:

- `router.py` — HTTP-слой: маршрут, схемы, зависимость доступа; бизнес-логики нет;
- `actions/` — сценарии записи: класс с `handle`;
- `service.py` — сценарии чтения и сборка ответов;
- `repository.py` — доступ к данным (SQLAlchemy), без правил;
- `models.py`, `schemas.py` — таблицы и Pydantic-схемы.

Сквозные правила:

- Транзакции — через `UnitOfWork` (`backend/app/shared/unit_of_work.py`).
- Ошибки — доменные исключения из `backend/app/core/errors.py` (код, HTTP-статус,
  конверт `{"error": {"code", "message", "details"}}`); `HTTPException` не бросаем.
- Права — только через `backend/app/core/rbac.py` (`WorkspaceMember`, `WorkspaceAdmin`,
  `WorkspaceOwner`); роли: `owner`, `admin`, `editor`, `super_admin`.
- Списки панели — с `page`/`page_size` (`app/shared/pagination.py`, по умолчанию 100,
  максимум 200); выборки по периоду (слоты, заявки) ограничиваются диапазоном дат, а не
  страницами.
- Внешние сервисы — за протоколами и фабриками (`app/modules/telegram/deps.py`,
  `app/shared/llm/deps.py`, `app/shared/vector/deps.py`), в тестах подменяются.
- Миграции — Alembic в `backend/alembic/versions/`, имя `NNNN_<тема>.py`; после правки
  моделей проверить `upgrade → downgrade → upgrade`.

## Frontend

- Компоненты — в `src/shared/ui`, доменные фичи — в `src/features`, сущности — в
  `src/entities`, страницы — в `src/pages`. Импорты через алиас `@/`.
- Запросы — TanStack Query: хуки в `features/*/hooks.ts`, HTTP — `shared/api/http-client`.
- Видимость элементов прав — по `workspace.role !== 'editor'` (`canEdit`/`canManage`).
- Формы — `react-hook-form` + `zod`; уведомления — `sonner`.

## Проверки перед сдачей

Backend (из корня):

```bash
make lint    # cd backend && uv run ruff check . && uv run ruff format --check .
make test    # cd backend && uv run pytest -q
```

Frontend:

```bash
cd frontend
npm run lint && npm run typecheck && npm run test && npm run build
```

Миграции (как в CI, на sqlite):

```bash
cd backend && uv run alembic upgrade head && uv run alembic downgrade base && uv run alembic upgrade head
```

UI-изменения дополнительно проверяются `npm run e2e` (Playwright, нужен
`npx playwright install --with-deps chromium`). Стиль коммита — как в истории:
`Область: что сделано (#NN)`.

## Разработка модулей

Модуль — самодостаточный пакет, который расширяет панель, API и бота без правок ядра.
Каркас: `backend/app/core/modules/`, контракт фронтенд-части — `frontend/src/modules/`.
Подробности — [docs/modules.md](docs/modules.md), эталонный пакет —
`backend/tests/fixtures/modules/demo/`, первый боевой модуль —
`backend/modules/booking/` ([docs/modules/booking.md](docs/modules/booking.md)).

### Контракт пакета

```
backend/modules/<key>/
  manifest.json        # ключ, имя, версия, core_api, backend, migrations, scenario_nodes, frontend
  module.py            # def register(registry) -> None
  models.py            # таблицы с префиксом <key>_
  routes.py            # маршруты панели (register_panel_router)
  public_routes.py     # публичный API (register_public_router), если нужен
  migrations/env.py    # from app.core.modules.migrate import run_module_env
  migrations/versions/ # ревизии модуля
```

- `key` — `^[a-z][a-z0-9_]{1,63}$`; `version` — semver и **ровно** git-тег `vX.Y.Z`
  модуля в GitLab; `core_api` не выше `CORE_API_VERSION` ядра.
- `register(registry)` объявляет только то, что нужно: маршруты, ноды сценария, кнопки
  (`mod:<key>:...`), приём сообщений, arq/cron-задачи, хук установки. Полный список
  методов — `ModuleRegistry` в `backend/app/core/modules/registry.py`.
- Миграции модуля идут со своей таблицей версий `alembic_version_<key>`: таблицу
  `alembic_version` ядра модуль не трогает.

### Обязательные правила

1. **Ядро не знает имён модулей.** В `app/` нет `if key == "<модуль>"`, списков модулей
   и их таблиц. Всё, что нужно ядру, модуль объявляет в `register(registry)`.
2. **Своя схема данных.** Таблицы — только с префиксом `<key>_`; изменения — своей
   миграцией в пакете модуля, а не в `backend/alembic/versions/`.
3. **Маршруты — только через реестр.** `include_router` в `app/main.py` не добавляем;
   монтирование делает `_mount_module_routers`, доступность — guard-зависимости
   (`require_module_installed`, `require_module_enabled`, `require_module_enabled_for_api`).
   Не установлен модуль — `409 module_not_installed`, выключен у ассистента —
   `404 module_disabled`.
4. **Права — через rbac.** Чтение модуля — `WorkspaceMember`, изменения —
   `WorkspaceAdmin`; редактор видит данные и не может их менять.
5. **Тексты — по-русски**, сообщения бота и карточки админам тоже.
6. **Ноды сценария** объявляются в `manifest.scenario_nodes`; тип `message` принадлежит
   ядру; данные ноды валидируются схемой, лишние поля запрещены.
7. **Кнопки Telegram** — данные `mod:<key>:<action>:<arg>`; кнопки сценария ядро
   маркирует `scn:...` и до модуля они не доходят — свою клавиатуру модуль отправляет
   сам (`NodeExecution.direct_buttons`).
8. **Фоновые задачи** — только `register_arq_function` / `register_cron_job`, чтобы они
   попали в `WorkerSettings`. Идемпотентность — на модуле (условные `UPDATE`), ошибки
   внешних сервисов логируются и не роняют задачу.
9. **Данные не удаляются** при выключении тумблера и удалении модуля с проекта: удаляются
   только строки `installed_modules`/`assistant_modules`, таблицы модуля остаются.
10. **Фронтенд-часть модуля — в сборке панели**, а не в скачиваемом пакете: каталог
    `frontend/src/modules/<key>/` и одна строка в `frontend/src/modules/index.ts`.
    Видимость решают данные API: вкладки — включённый у ассистента модуль, ноды — модуль,
    установленный на проект.
11. **Версии — git-теги.** Обновление модуля — новый тег `vX.Y.Z` и та же версия в
    `manifest.json`; ядро скачивает архив тега в `MODULES_CACHE_DIR/<key>/<version>/`.
12. **Ошибки — доменные** (`ModuleNotAvailableError`, `ModuleAccessDeniedError`,
    `ModuleIncompatibleError` и т. п. из `backend/app/core/errors.py`), с понятным
    русским текстом и `details`, если они помогают.

### Тесты и проверки модуля

- Backend: `backend/tests/test_<key>_*.py`, общие фикстуры каркаса —
  `backend/tests/modules_support.py`; у «Записей» — `backend/tests/booking_support.py`.
  Покрывайте установку и ошибки доступа, жизненный цикл данных, права и паритет
  каналов (панель, бот, публичный API).
- Frontend: тесты рядом с кодом (`frontend/src/modules/<key>/**/*.test.tsx`), прогон —
  `npm run test` в `frontend/`.
- Миграции модуля локально: `cd backend && uv run python -m app.core.modules.migrate`
  (или `make migrate`, который сначала поднимает ядро).
- После правок — общие проверки из раздела «Проверки перед сдачей»; документация модуля
  обновляется вместе с кодом (`docs/modules.md`, `docs/modules/<key>.md`, `CHANGELOG.md`).
