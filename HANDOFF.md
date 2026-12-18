# HANDOFF — задача #82

**Задача:** #82 «Архитектурная причёска по итогам аудита: безопасность, слои backend, MCP, FSD, CI/CD».

**Статус:** `in_progress`. Пакеты 1–5 выполнены: безопасность P1, аудит/scopes/email/целостность/guard, наблюдаемость и CI, Frontend (FSD, error boundary, OpenAPI-типы), Backend (UoW, вебхук 503, Telegram-клиент, миграции модулей, пагинация). Остаются остаток P1 Backend, P2 и 7 решений. Следующие пакеты — только после отдельного «да».

## Сделано (Пакет 1)

- Маскировка Telegram-токенов `bot<id>:<token>` в логах; для `httpx` и `httpcore` установлен уровень `WARNING`.
- `/media` отдаёт только `/media/avatars`; документы отвечают 404 в FastAPI и nginx.
- SSRF-guard `backend/app/shared/ssrf.py` для `external_kb_url`: только `https`, DNS/IP-проверка всех адресов, allowlist `EXTERNAL_KB_ALLOWED_HOSTS`, без редиректов, проверка при сохранении и при каждом запросе.
- Лимиты `/auth/refresh`, тест-чата по IP и публичных маршрутов booking по id ключа API.
- IP клиента — правый недоверенный `X-Forwarded-For` через `TRUSTED_PROXY_NETWORKS`.
- `trace_id`/`X-Request-ID`, generic `internal_error`, санитизация ошибок тест-чата и `task_status`, заголовки безопасности и CSP-Report-Only в FastAPI и nginx.

## Сделано (Пакет 2)

- **Аудит-журнал.** Модуль `backend/app/modules/audit/` (`AuditLog`, таблица `audit_logs`, миграция `0015_audit_log`), запись через `record_audit`; чтение: `GET /api/v1/workspaces/{workspace_id}/audit-logs` (`WorkspaceAdmin`) и `GET /api/v1/admin/audit-logs` (`SuperAdmin`). Действия: `workspace.invite_created`, `workspace.invite_revoked`, `workspace.invite_accepted`; `api_key.created`, `api_key.rotated`, `api_key.revoked`; `billing.request_price_updated`, `billing.balance_topped_up`, `billing.promo_created`, `billing.promo_updated`, `billing.promo_deleted`; `module.installed`, `module.uninstalled`, `module.assistant_settings_updated`. Без секретов; снимок автора `actor_email`; `workspace_id` nullable. UI, автоочистки и отдельного API смены роли нет — роль фиксируется в инвайтах и принятии.
- **Scopes API-ключей.** `query`, `tasks`, `task_status`, `modules`; по умолчанию все 4 для существующих и новых ключей. Модель `ApiKey.scopes` (JSON), миграция `0016_api_key_scopes`. `require_api_scope` и `InsufficientScopeError` → 403 `insufficient_scope` с `details.required_scope`. Проверка на публичном API query/tasks/task_status и общий `modules` на публичных маршрутах модулей (`require_module_enabled_for_api`). Панельные create/rotate принимают необязательное тело `{"scopes": [...]}`; rotate без тела сохраняет текущие scopes. Фронт API-доступа показывает и выбирает scopes.
- **Email.** `EmailNotConfirmedError` 403 `email_not_confirmed` в `LoginUserAction`, `RefreshSessionAction`, `get_current_user` и `AcceptInviteAction`. `POST /api/v1/auth/resend-confirmation` — публичный, тело `{"email": "..."}`; anti-enumeration: всегда 200 `{"status": "sent", "email": ...}`, письмо уходит только существующему неподтверждённому. Первый пользователь при bootstrap и `seed-superadmin` подтверждены. Фронт регистрации и входа обновлён: состояние «Проверьте почту», повторная отправка. Refresh-токен при отказе не отзывается.
- **Целостность модулей.** ENV `MODULES_ARCHIVE_SHA256` (CSV `key@version=<64 hex>`, валидация в `Settings`, проброшена в compose backend/worker/x-backend-env). Для GitLab-архива checksum обязателен: sha256 сверяется до распаковки, манифест `key`/`version` проверяется, кэш-маркер `.archive_sha256`; cache-hit без маркера или с неверным маркером перекачивается. Локальные модули sha256 не требуют. Ошибка `ModuleIntegrityError` 422 `module_integrity_failed`. Ограничение: `loader.discover_cached_modules` не проверяет маркер при старте; подпись не реализована — sha256 как trust anchor.
- **Guard.** Security-floor (`INJECTION`/`REVEAL`/`SECURITY`/identity-override/injection-profile) работает всегда независимо от `strict_mode`; strict дополнительно проверяет code/creative/blocked_topics/off-topic и LLM-классификатор. Outbound guard в strict проверяет итоговый текст всегда, включая `tool_calls` и `facts.client_reply`. Шаблон заявки `turn.lead` не проверяется; регенерация идёт с `tools=[]`; пишутся события `in`/`out`; UI-текст `dialog-guard-section` обновлён.

## Сделано (Пакет 3)

- **Логи.** `LOG_LEVEL` (допустимые уровни `CRITICAL/ERROR/WARNING/INFO/DEBUG`) и `LOG_FORMAT=text|json`. `trace_id` передаётся в записи лога через `ContextVar` (`TraceIdFilter`): в текстовом формате — `trace_id=...` при наличии, в JSON — поле `trace_id`; исключение в JSON пишется строкой. `SecretRedactionFilter` маскирует токены, ключи и пароли в сообщении, `exc_info` и `stack_info` (в том числе в JSON-выводе).
- **Health.** `GET /api/v1/live` отвечает `{"status":"ok"}`; `GET /api/v1/ready` проверяет БД и Redis (`db`: `ok|error`, `redis`: `ok|error|skipped`) и возвращает 503 при ошибке БД или Redis. `GET /api/v1/health` сохранён. Healthcheck в `backend/Dockerfile` и compose переведён на `/api/v1/live`.
- **mypy.** `mypy` добавлен в dev-зависимости, в `backend/pyproject.toml` заведена секция `[tool.mypy]`, добавлена команда `make mypy`. Исправлено 33 ошибки; `uv run mypy app` проходит по 212 файлам.
- **CI.** В job `backend` добавлен шаг `mypy`; добавлены job `secrets` (gitleaks с `.gitleaks.toml`) и job `docker` (сборка образов backend и frontend без push). Postgres-тесты в CI пока не добавлены.

## Сделано (Пакет 4)

- **FSD-границы в ESLint.** `frontend/eslint.config.js` проверяет слои правилом `no-restricted-imports` (`shared`, `entities`, `features`, `widgets`, `pages`, `app`); импорт сущности мимо `index.ts` запрещён. `WorkspaceRole` и подписи ролей вынесены в `shared/lib/workspace-role.ts`, `workspaceKeys` — в `entities/workspace/keys.ts`, API и хуки ассистента — в `entities/assistant/`, `AssistantAvatar` — в `entities/assistant/ui/`, мастер и панель ассистентов — в `widgets/assistants-panel/`.
- **ErrorBoundary.** `frontend/src/shared/ui/error-boundary.tsx`: экран «Что-то пошло не так» с кнопками «Перезагрузить страницу» и «На главную», идентификатор ошибки (`traceId`, `requestId`, `digest`) показывается только при наличии. Подключён в `app/App.tsx` над `AppRoutes`; страницы в `app/routes.tsx` обёрнуты отдельной границей с `Suspense`.
- **Типы OpenAPI.** `openapi-typescript` и скрипты `api:schema`, `api:types`, `api:check`; сгенерированные `src/shared/api/generated/openapi.json` и `schema.d.ts` закоммичены и исключены из ESLint/Prettier. `GuardEventDto` использует `components['schemas']['GuardEventRead']`. В CI `api:check` не подключён.
- **Тесты.** 258 тестов в 52 файлах; обновлены `docs/testing.md` и `CHANGELOG.md`.

## Сделано (Пакет 5)

- **UnitOfWork.** В `backend/app/shared/unit_of_work.py` ошибка `commit()` на выходе из контекста вызывает `rollback()` и пробрасывается дальше; тест — `backend/tests/test_unit_of_work.py`.
- **Вебхук Telegram.** В `backend/app/modules/telegram/router.py` при неудачном `safe_enqueue` запись `processed_updates` удаляется отдельной транзакцией, ответ — `503 queue_unavailable`, Telegram повторит доставку. Индекс `processed_updates.created_at` — миграция `0017_processed_updates_created_idx` (`ix_processed_updates_created_at`).
- **Клиент Telegram.** `TelegramClientProtocol` в `backend/app/modules/telegram/client.py`; сетевые ошибки и ответы `429`/`500`/`502`/`503`/`504` повторяются до трёх попыток с экспоненциальным backoff и jitter (от 1 с, потолок 30 с); `retry_after` учитывается до 30 с, больше — ошибка сразу; токен маскируется в текстах исключений.
- **Миграции модулей.** `apply_module_migrations_async` сериализует применение по `module_key`: на SQLite — `asyncio.Lock` процесса, на PostgreSQL — `pg_advisory_lock` на отдельном соединении с `lock_timeout` 30 с. Ошибка — `ModuleMigrationError` (`module_migration_failed`, 500; таймаут блокировки — 503) с понятным текстом; установка переводит строку в `failed` с текстом в `error`, повторная установка допустима.
- **Пагинация.** `page`/`page_size` (по умолчанию 100, максимум 200, формы ответов-массивов сохранены) добавлены пользователям бота (`tag` фильтруется в Python после SQL-выборки), тегам, рассылкам, версиям сценария, сценариям ассистента, API-ключам, каталогу модулей, модулям ассистента, промокодам. Записи «Записей» без дат ограничены окном −30…+90 дней в таймзоне ассистента.

## Изменённые файлы

- `backend/app/core/` — `config.py`, `logging.py`, `middleware.py`, `errors.py`, `rate_limit.py`, `models.py`; `backend/app/main.py`; `backend/app/shared/responses.py`, `ssrf.py`, `rag_search/`.
- Аудит: `backend/app/modules/audit/`, `backend/alembic/versions/0015_audit_log.py`, `backend/alembic/env.py`; вызовы в `workspaces/router.py`, `billing/admin_router.py`, `public_api/panel_router.py`, `core/modules/service.py`.
- Scopes: `backend/app/modules/public_api/` (`scopes.py`, `keys.py`, `models.py`, `panel_router.py`, `router.py`, `schemas.py`, `service.py`), `backend/alembic/versions/0016_api_key_scopes.py`, `backend/app/core/modules/runtime.py`.
- Email: `backend/app/core/rbac.py`, `backend/app/modules/auth/` (`router.py`, `schemas.py`, actions), `backend/app/modules/workspaces/actions/accept_invite_action.py`.
- Модули: `backend/app/core/modules/sources.py`, `service.py`, `router.py`; настройки и ошибки — `backend/app/core/config.py`, `backend/app/core/errors.py`.
- Guard: `backend/app/modules/chat/guard_in.py`, `pipeline.py`; `openspec/changes/assistant-guard-policy/`.
- Backend: `backend/app/modules/chat/router.py`, `backend/app/modules/knowledge/`, `backend/modules/booking/public_routes.py`; `backend/tests/` — новые и обновлённые тесты.
- Frontend: `frontend/src/features/api-access/`, `frontend/src/entities/api-key/`, `frontend/src/features/auth/`, `frontend/src/pages/register.tsx`, `confirm-email.tsx`, `frontend/src/features/assistants/ui/dialog-guard-section.tsx` и тест настроек, `frontend/src/shared/api/errors.ts`; `frontend/nginx.conf`.
- Конфигурация: `docker-compose.yml`, `docker-compose.prod.yml`, `.env.example`.
- Наблюдаемость и CI (Пакет 3): `backend/app/core/logging.py`, `backend/app/core/config.py`, `backend/app/main.py`; `backend/tests/test_observability.py`; `backend/Dockerfile`, `docker-compose.yml`, `docker-compose.prod.yml`; `backend/pyproject.toml`, `backend/uv.lock`; `Makefile`; `.github/workflows/ci.yml`.
- Frontend (Пакет 4): `frontend/eslint.config.js`, `frontend/package.json`, `frontend/scripts/`, `frontend/src/shared/ui/error-boundary.tsx`, `frontend/src/shared/api/errors.ts`, `http-client.ts`, `frontend/src/shared/api/generated/`, `frontend/src/app/App.tsx`, `routes.tsx`, `frontend/src/entities/assistant/`, `frontend/src/entities/workspace/keys.ts`, `frontend/src/features/assistants/`, `frontend/src/widgets/assistants-panel/`, `frontend/src/shared/lib/workspace-role.ts`.
- Backend (Пакет 5): `backend/app/shared/unit_of_work.py`, `pagination.py`; `backend/app/modules/telegram/` (`router.py`, `client.py`, `models.py`, `repository.py`, `webhook.py`); `backend/app/core/modules/` (`migrate.py`, `service.py`, `router.py`); `backend/app/modules/engagement/` (`router.py`, `repository.py`); `backend/app/modules/scenarios/` (`router.py`, `service.py`, `repository.py`); `backend/app/modules/public_api/panel_router.py`; `backend/app/modules/billing/admin_router.py`; `backend/modules/booking/routes.py`; `backend/alembic/versions/0017_processed_updates_created_idx.py`; `backend/tests/test_unit_of_work.py` и обновлённые тесты.
- Документация: `docs/`, `README.md`, `CHANGELOG.md`.

## Проверки

- `make lint` — зелёный.
- `make mypy` — зелёный (212 файлов, 33 ошибки исправлены).
- Полный `pytest -q` (Пакет 5): **952 passed, 7 skipped** (959 тестов, 232 с).
- Frontend (Пакет 4): 258 тестов в 52 файлах; `lint`/`typecheck`/`test`/`build` описаны в `docs/testing.md`.
- Миграции на sqlite: `upgrade head → downgrade base → upgrade head` успешно (head `0017_processed_updates_created_idx`).
- `docker compose config` для обоих compose — успешно.
- `git diff --check` — чисто.

## Осталось

**Остаток P1 Backend:**
- Прямые `session.commit()` в роутерах `billing/workspaces/public_api` вместо `UnitOfWork`.
- `backend/modules/booking/service.py` коммитит мимо `UnitOfWork`.
- Файлы больше 500 строк (`booking/service.py`, `chat/pipeline.py`, `booking/bot.py`, `chat/guard_in.py`, `booking/llm_tools.py`).
- `tag`-фильтр в Python в `engagement/repository.py::list_bot_users`.
- PostgreSQL в CI; ветка `pg_advisory_lock` в `migrate.py` не тестируется (на SQLite проверяется только `asyncio.Lock`).

**P2:**
- UI-дубли/длины/цвета/`noUncheckedIndexedAccess`, Dockerfile, `Settings extra=forbid`, индекс `PromoRedemption`, загрузчик модулей, `/docs`+openapi, корневые ARCHITECTURE/STRUCTURE/MAP, openspec.

**7 решений из описания задачи (не зафиксированы):** Next.js vs Vite; комментарии; `enabled_modules`; Postgres в Dokploy; права редактора; дизайн-референс; вложенный Settings.

**Известные ограничения Пакета 2:**
- Аудит без UI и ретеншена; отдельного API смены роли нет — роль фиксируется в инвайтах и принятии.
- `loader.discover_cached_modules` не проверяет `.archive_sha256` при старте.
- Refresh-токен при `email_not_confirmed` не отзывается.
- Подпись архивов модулей не реализована, sha256 — trust anchor.
- Billing-маршруты не описаны в `docs/api.md`.

**Известные ограничения Пакета 3:**
- `/ready` показывает `redis: skipped`, если клиент Redis не создан (в том числе при недоступности Redis на старте); в этом случае готовность зависит только от БД.
- `trace_id` пишется в лог только при активном `ContextVar`; `exc_info` в JSON появляется только у записи с исключением.
- Job `docker` и job `secrets` (gitleaks) локально не запускались — проверены конфигурация, lint, mypy и тесты.

**Известные ограничения Пакета 4–5:**
- `npm run api:check` реализован, но в CI не подключён.
- `ApiError` берёт `traceId` из конверта ошибки или заголовка `X-Request-ID` для ответов сервера; локально создаваемая ошибка «Сессия истекла» (`frontend/src/features/auth/api.ts`) остаётся без `trace_id`.
- Ветка `pg_advisory_lock` в `apply_module_migrations_async` (PostgreSQL, `lock_timeout` 30 с, `503` при таймауте) тестами не покрыта: на SQLite проверяется только `asyncio.Lock`.

## Следующий шаг

Остаток P1 Backend, затем P2 и фиксация 7 решений — после отдельного «да» человека. После полной приёмки #82 удалить `HANDOFF.md`.

## Критерии приёмки

- P0 и P1-безопасность закрыты и покрыты регрессионными тестами (Пакеты 1 и 2); Пакеты 3–5 выполнены.
- Решения по 7 расхождениям ещё не записаны — зафиксировать до полной приёмки.
- `make lint`, `make test`, миграции `upgrade → downgrade → upgrade`, frontend `lint`/`typecheck`/`test`/`build` зелёные.
- Документация обновлена вместе с кодом.
