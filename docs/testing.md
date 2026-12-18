# Тесты и проверки

Что и как проверяется в проекте, какие команды запускать и что остаётся вне покрытия.
Смежные документы: [architecture.md](architecture.md), [deployment.md](deployment.md),
[operations.md](operations.md).

## 1. Backend

Тесты лежат в `backend/tests`, запускаются из `backend/`:

```bash
cd backend && uv run pytest -q     # то же, что make test из корня
cd backend && uv run mypy app      # то же, что make mypy из корня
```

`mypy` — dev-зависимость (`uv sync` ставит её вместе с тестами); в CI проверка типов идёт
после ruff и до pytest.

Сейчас это **959 тестов** (952 проходят, 7 пропускаются: конкурентность биллинга в
`test_billing_concurrency_pg.py` проверяется только на PostgreSQL, нужен `TEST_PG_URL`).
Настройки pytest — в `backend/pyproject.toml`: `asyncio_mode = "auto"`, `testpaths = ["tests"]`,
`pythonpath = ["."]`. Из них **77** относятся к конструктору ответов: `tests/test_scenarios.py`
(27), `tests/test_scenario_engine.py` (11), `tests/test_scenario_classifier.py` (11),
`tests/test_scenario_telegram.py` (15), `tests/test_scenario_generation.py` (9),
`tests/test_scenario_limits.py` (4). Страховка диалога — **177** тестов в пяти файлах:
`test_guard_in.py` (85), `test_guard_out.py` (16), `test_guard_api.py` (13),
`test_guard_booking.py` (62), `test_guard_migration.py` (1).

Как устроено окружение (`backend/tests/conftest.py`):

- база — SQLite в памяти через `aiosqlite` (`create_async_engine` + `StaticPool`), схема
  создаётся из метаданных моделей;
- приложение собирается настоящим `create_app()` и общается с тестами через
  `httpx.AsyncClient` с `ASGITransport` — то есть запросы проходят реальный стек
  FastAPI: роутеры, зависимости, RBAC, обработчики ошибок;
- подменяются только внешние границы, через `dependency_overrides`: `FakeVectorStore`
  вместо Qdrant, `FakeEmbedder` и `FakeChat` вместо LLM (у `FakeChat` есть очередь `answers`:
  ответы выдаются по одному — это нужно там, где модель вызывается дважды, например при
  регенерации после выход-гарда), фабрика клиента Telegram, `FakeEmailSender` вместо SMTP,
  `FakeCache` вместо Redis, очередь задач-заглушка.

| Файл | Что проверяет |
|---|---|
| `test_auth.py` | регистрация, вход, ротация refresh, выход, `/me` |
| `test_unit_of_work.py` | ошибка `commit()` в `UnitOfWork` откатывает транзакцию и пробрасывается дальше |
| `test_auth_iteration2.py` | сид супер-администратора, подтверждение email и перевыпуск токена, публичная карточка приглашения |
| `test_email_confirmation.py` | обязательное подтверждение email: отказ входа/refresh/`CurrentUser`/принятия приглашения (`403 email_not_confirmed`), публичный `resend-confirmation` без раскрытия аккаунта, инвалидация прежних токенов, rate limit по IP, первый пользователь подтверждён |
| `test_audit_log.py` | аудит-журнал: записи приглашений, ключей API, биллинга и модулей, отсутствие дубля при идемпотентном пополнении, доступ `WorkspaceAdmin`/`SuperAdmin`, фильтры, пагинация, запись в транзакции вызывающего |
| `test_api_key_scopes.py` | scopes API-ключей: значения и нормализация, права по умолчанию, проверка `query`/`tasks`/`task_status`/`modules`, `403 insufficient_scope`, тела создания/перевыпуска, миграция `0016_api_key_scopes` |
| `test_modules_integrity.py` | целостность архивов модулей: разбор и валидация `MODULES_ARCHIVE_SHA256`, обязательность записи для GitLab, проверка sha256 и манифеста, маркер `.archive_sha256` и перекачка кэша, локальные модули без SHA-256 |
| `test_modules_audit.py` | аудит модульной системы: установка/обновление/удаление и тумблеры ассистента пишутся, неудачная установка и повтор без изменений — нет |
| `test_rbac.py` | матрица ролей и формат ошибок |
| `test_workspaces.py` | создание Workspace, настройки, роли, участники, приглашения |
| `test_workspace_cleanup.py` | удаление Workspace: webhook'и, файлы, коллекция Qdrant |
| `test_assistants.py` | CRUD ассистента, токен, webhook, дублирование, аватар, RBAC |
| `test_documents.py` | загрузка, лимиты, парсинг, индексация, удаление, RBAC |
| `test_chat_pipeline.py` | тест-чат и проверка доставки: пайплайн, fallback, права |
| `test_leads_chat.py` | заявки из свободного диалога: вызов инструмента `create_lead`, неполные данные, `partial` как доставка, полный провал с честным текстом |
| `test_leads_scenario.py` | заявка из сценария и правка ложного обещания, когда карточка не дошла |
| `test_leads_callback.py` | старая карточка заявки: нажатие `lead:` гасится «Кнопка больше не действует.», статус не меняется, карточка после доставки уходит без кнопок |
| `test_leads_guard.py` | guard ответа: вырезание утверждений о передаче без инструмента, вопросы и предложения не трогаются |
| `test_leads_api.py` | маршруты заявок: поля списка, фильтры по статусу и доставке, карточка, заявка другого ассистента |
| `test_leads_migration.py` | миграция `0012_leads_without_confirmation`: прежние статусы решения сводятся к `done`, `downgrade` возвращает их обратно |
| `test_guard_in.py` | вход-гард: базовая защита (инъекции, раскрытие промпта, уязвимости/взлом, джейлбрейк) работает и при `strict_mode = false`; строгий режим дополнительно закрывает код, стихи/песни/сказки, `blocked_topics` и офтоп по `topic_scope`; классификатор темы за флагом и его таймаут (fail-open), POLICY выше инструкций владельца, обычные вопросы без ложных срабатываний |
| `test_guard_out.py` | выход-гард: код и инструкции по безопасности в ответе, `<form>`, PowerShell, код в прозе, стихотворный ответ (список услуг с ценами не блокируется), одна регенерация с усиленной политикой, повторное нарушение с шаблонным отказом, `strict_mode = false` возвращает грязный ответ, проверка текста после `tool_calls` и повтор без инструментов |
| `test_guard_api.py` | политика в API: дефолты, поля в карточке, частичный `PATCH` и очистка темы `null`, валидация (промпт 10000, тема 500, темы 20×64), журнал `guard-events` — порядок, `limit`, права редактора, чужой ассистент |
| `test_guard_migration.py` | миграция `0011_assistant_guard_policy`: колонки политики и таблица `guard_events` на SQLite |
| `test_modules_tools.py` | инструменты модулей в ядре: предлагаются только у установленного и включённого модуля, вызов уходит в обработчик модуля, результат возвращается модели сообщением роли `tool`, два шага по порядку и лимит шагов, сбой/таймаут/неизвестное имя дают структурированную ошибку и не рвут пайплайн, два сбоя подряд — эскалация с честным текстом клиенту, одиночный и типизированный отказ администраторов не тревожат, клиент разбирает `tool_call_id` |
| `test_guard_booking.py` | гард записи: вырезание обещаний брони, удержания окна, реквизитов «следом», подтверждения администратором, владельцем и сотрудником по имени; вопросы и предложения остаются; честный текст берётся из фактического состояния инструментов; в пайплайне — реальная фраза бота, вопрос про администратора и подмена обещания честным ответом; гард работает и без сессии |
| `test_booking_llm_tools.py` | инструменты «Записей»: свободные слоты только из БД и с потерей занятого времени, день по названию и `no_slots`, удержание слота с реквизитами, повтор без второй записи, занятый слот `slot_unavailable`, пустые реквизиты дают `payment_not_configured` и карточку администраторам, сбой модуля — типизированная ошибка, `booking_status` только про свои записи, запись без предоплаты сразу `booked`, срок оплаты ограничен началом слота, инструменты и подсказка исчезают при выключенном модуле |
| `test_booking_receipt.py` | чек: правила проверки (не чек, незавершённый платёж, маленькая сумма, чужой получатель, даты, дубль файла), перебор vision-моделей и PDF без текстового слоя, число попыток, ручной разбор — две неудачи подряд и нечитаемый файл на последней попытке, обычный отказ и дубль на разбор не уходят, ручное принятие переводит запись в `booked`, причины и роли (`403` редактору, `422` без причины) |
| `test_booking_bot.py` | бот «Записей»: текст предоплаты без заглушек, отсутствие окон без отсылки к администратору, фото и PDF чека, текст вместо файла, старые кнопки решений только объясняют, «Мои записи», `/записаться` без сценария, свободный диалог через инструменты с чеком, обещания окна и куратора не доходят до клиента |
| `test_booking_migration.py` | миграции модуля: прежние статусы сводятся к `booked`/`cancelled`, `downgrade` возвращает их обратно, `0005_booking_receipt_review` вверх и вниз без потери данных прежних записей |
| `test_telegram_webhook.py` | секрет вебхука, идемпотентность (повтор `update_id`), сбой очереди — `503 queue_unavailable` и снятие `processed_updates` с повторной обработкой, диалоги, эскалация (в том числе два сбоя инструмента подряд — карточка «инструмент модуля отказал дважды подряд» и честный текст клиенту при кулдауне), теги |
| `test_telegram_formatting.py` | markdown → HTML Telegram, текст без разметки, разбивка сообщений длиннее 4096 символов |
| `test_telegram_client_base_url.py` | подстановка `base_url` клиента Telegram: адрес прокси в `/bot<token>/<method>`, хвостовой слеш, значение по умолчанию в `Settings` |
| `test_telegram_files.py` | файлы Telegram: `getFile`, скачивание с лимитом размера (доменная ошибка `file_too_large`), отправка фото и документа |
| `test_engagement.py` | пользователи бота, теги, сообщения, рассылки; пагинация `page`/`page_size` пользователей, тегов и рассылок, фильтр по тегу после SQL-выборки |
| `test_modules_migrations.py` | миграции модуля: своя таблица версий `alembic_version_<key>`, последовательный запуск параллельных применений на SQLite, ошибка миграции — `module_migration_failed`, статус `failed` с текстом и повторная установка |
| `test_modules_api.py` | модули ассистента: тумблеры, настройки, пагинация `page`/`page_size` |
| `test_modules_catalog.py` | каталог модулей: локальные и GitLab-источники, установка, ошибки, пагинация каталога |
| `test_api_keys.py` | ключи API: показ значения один раз, маскировка, пагинация списка, перевыпуск и отзыв |
| `test_llm_resolver.py` | приоритет ключей LLM: Workspace → глобальный → `llm_not_configured` |
| `test_llm_vision.py` | vision-вызов LLM: изображения уходят data-URL, `max_tokens` передаётся, пустой ответ и ошибка провайдера — доменные ошибки |
| `test_modules_prompt.py` | подсказки модулей в системном промпте: есть у включённого, нет у выключенного и неустановленного, runtime отдаёт только включённые |
| `test_rate_limit.py` | rate limit и ретраи клиента Telegram |
| `test_reactivation_cleanup.py` | реактивация молчащих пользователей и очистка токенов |
| `test_scenarios.py` | JSON-схема v1 и её лимиты, чтение документа без версии схемы как v1, отказ незнакомой версии, валидатор графа, CRUD, публикация версии и откат, пагинация истории версий и сценариев ассистента, активация с приоритетом, права редактора, изоляция Workspace |
| `test_scenario_engine.py` | движок: старт, кнопки, «продолжить сразу», ветка по смыслу через matcher, тупики, сбор заявки, TTL состояния, Fallback-старт |
| `test_scenario_classifier.py` | классификатор на моке LLM: приоритет против уверенности, tie-breaker, порог уверенности, кэш, таймаут и деградация, отсев черновиков и выключенных сценариев |
| `test_scenario_telegram.py` | сценарии в pipeline Telegram: ответ вместо RAG, Fallback-нода, кнопка собирает заявку и передаёт оператору, истёкшее состояние уходит в базу знаний |
| `test_scenario_generation.py` | каталог заготовок без LLM, ретраи и отказ генерации, лимиты нод и генераций, применение черновика к боту, права администратора |
| `test_scenario_limits.py` | лимиты сценариев и нод (`409`), read-only при понижении лимита, лимит генераций |

Файлы и наборы запускаются и точечно — так проверяют один участок без полного прогона
(фикстуры «Записей» — `backend/tests/booking_support.py`, общий каркас модулей —
`backend/tests/modules_support.py`):

```bash
cd backend
uv run pytest tests/test_booking_receipt.py -q          # чек и ручной разбор
uv run pytest tests/test_booking_llm_tools.py -q        # инструменты «Записей»
uv run pytest tests/test_guard_booking.py -q            # гард записи
uv run pytest tests/test_modules_tools.py -q            # инструменты модулей в ядре
uv run pytest tests/test_booking_bot.py -q              # диалог бота
uv run pytest tests/test_booking_migration.py -q        # миграции модуля
uv run pytest tests/test_booking_llm_tools.py -k hold -q  # только удержание слота
```

Линтер и форматирование:
```bash
make lint    # cd backend && uv run ruff check . && uv run ruff format --check .
make fmt     # автоисправление
```

## 2. Frontend

Команды запускаются из `frontend/` или через `npm --prefix frontend`.

| Команда | Что делает |
|---|---|
| `npm run lint` | ESLint по проекту |
| `npm run typecheck` | `tsc -b --noEmit` |
| `npm test` | `vitest run` — юнит-тесты |
| `npm run build` | `tsc -b && vite build` |
| `npm run e2e` | `playwright test` |
| `npm run api:schema` | выгружает `openapi.json` из `backend/` в `src/shared/api/generated/openapi.json` |
| `npm run api:types` | генерирует `src/shared/api/generated/schema.d.ts` через `openapi-typescript` |
| `npm run api:check` | генерирует типы во временный каталог и сверяет с закоммиченным `schema.d.ts`; при расхождении exit 1 |

Юнит-тесты — **258 тестов** в 52 файлах, окружение `jsdom`
(`frontend/vitest.config.ts`: `setupFiles: ['./src/test/setup.ts']`,
`restoreMocks: true`, алиас `@` → `src`). Страховка диалога: `features/assistants/ui/assistant-settings-form.test.tsx`
(блок «Защита диалога»), `features/assistants/schemas.test.ts` (лимит промпта 10000),
`entities/assistant/mappers.test.ts` (поля политики). API-доступ и подтверждение email:
`features/api-access/ui/api-access-panel.test.tsx` (права ключа бейджами, выбор scopes и
диалог перевыпуска), `features/auth/ui/auth-forms.test.tsx` (регистрация без входа,
состояние «Проверьте почту», повторная отправка, `email_not_confirmed` на входе). Тесты модуля «Записи» лежат рядом с кодом —
`src/modules/booking/**/*.test.*`; один файл запускается так:

```bash
cd frontend && npx vitest run src/modules/booking/ui/appointment-card.test.tsx
```

Границы FSD проверяет ESLint (`frontend/eslint.config.js`, встроенное правило
`no-restricted-imports`): `shared` не импортирует `entities`, `features`, `widgets`,
`pages` и `app`; `entities` — `features`, `widgets`, `pages`, `app` и другие сущности;
`features` — другие фичи, `widgets`, `pages` и `app`; `widgets` — `pages` и `app`; `pages` —
`app`. Импорт сущности запрещён мимо её `index.ts` (`@/entities/<сущность>/<файл>`). Слой
`modules` и тестовые файлы (`*.test.*`, `src/test/**`) из правил исключены; точечных
исключений нет.

Ошибки рендера и загрузки lazy-чанков ловит `ErrorBoundary`
(`frontend/src/shared/ui/error-boundary.tsx`): экран «Что-то пошло не так» с кнопками
«Перезагрузить страницу» и «На главную», идентификатор ошибки (`traceId`, `requestId`,
`digest`) показывается только при наличии, ошибка один раз пишется в `console.error`.
Граница верхнего уровня подключена в `app/App.tsx` над `AppRoutes`, а страницы в
`app/routes.tsx` обёрнуты отдельной границей с `Suspense`, чтобы при сбое страницы
навигация `AppShell` оставалась.

Контракт OpenAPI: `npm run api:schema` (нужны `uv` и зависимости `backend/`) выгружает
`src/shared/api/generated/openapi.json`, `npm run api:types` строит
`src/shared/api/generated/schema.d.ts`, `npm run api:check` сверяет генерацию с закоммиченным
файлом. Сгенерированные файлы исключены из ESLint и Prettier. Пример использования —
`GuardEventDto` в `entities/assistant/mappers.ts` через
`components['schemas']['GuardEventRead']`. В CI-джоб `frontend` проверка `api:check` пока не
включена: подключение пайплайна — отдельной задачей.

| Файл | Что проверяет |
|---|---|
| `src/shared/api/http-client.test.ts` | HTTP-клиент: заголовки, разбор ошибок, обновление сессии |
| `src/features/assistants/schemas.test.ts` | валидация формы ассистента |
| `src/widgets/assistants-panel/create-assistant-wizard.test.tsx` | шаги мастера создания ассистента |
| `src/shared/ui/error-boundary.test.tsx` | экран ошибки, перезагрузка, trace-идентификатор, ошибка lazy-чанка, нормальное дерево |
| `src/features/knowledge/lib/validate-files.test.ts` | проверка файлов перед загрузкой |
| `src/features/knowledge/ui/document-uploader.test.tsx` | компонент загрузки документов |
| `src/features/engagement/schemas.test.ts` | валидация рассылки |
| `src/features/engagement/lib/user-filters.test.ts` | фильтры списка пользователей бота |
| `src/features/engagement/ui/assistant-broadcasts-panel.test.tsx` | панель рассылок |
| `src/features/leads/ui/leads-panel.test.tsx` | панель заявок: клиент, услуга, статус и ошибка доставки, подсказка «не заданы администраторы», скрытие действий администратора («Отправить повторно», «Отметить обработанной») от редактора, отметка `done` через `PATCH`, повторная отправка карточки |
| `src/entities/scenario/mappers.test.ts` | мапперы сценария и AI-генерации: черновик, граф, предупреждения, попытки, заготовка с промптом, результат применения к ассистенту, признак read-only |
| `src/features/scenarios/lib/builder-graph.test.ts` | граф конструктора: роли нод из `meta`, выходы кнопок, режимы связей, сохранение без потерь |
| `src/features/scenarios/lib/graph-issues.test.ts` | локальный валидатор холста, предупреждения, слияние с замечаниями сервера, переход к ноде |
| `src/features/scenarios/lib/scenario-errors.test.ts` | тексты ошибок сценариев: лимит генераций, нод и сценариев из `details`, режим только чтения, причина отказа модели |
| `src/features/scenarios/lib/test-chat-engine.test.ts` | локальный движок тест-чата: кнопки, «продолжить сразу», ветка по смыслу, цикл, конец ветки |
| `src/features/scenarios/hooks.test.tsx` | хуки AI-генерации: каталог заготовок, отправка промпта и разбор ответа с предупреждениями, применение черновика к ассистенту |
| `src/features/scenarios/ui/scenario-canvas.test.tsx` | холст: стартовая нода, панель проверки, переход к проблеме, открытие тест-чата |
| `src/features/scenarios/ui/scenario-test-chat.test.tsx` | тест-чат: стартовая нода, нажатие кнопки, свободное сообщение, сброс |
| `src/modules/booking/ui/appointment-card.test.tsx` | карточка записи «Записей»: клиент, слот, предоплата и история событий, принятый чек и дата оплаты, отмена, бейдж «Чек на проверке» и ручное принятие с обязательной причиной, у роли без прав действия скрыты |
| `src/features/api-access/ui/api-access-panel.test.tsx` | панель API-доступа: показ ключа один раз, права ключа бейджами, выбор scopes при создании и перевыпуске, отзыв и отключение API |
| `src/features/auth/ui/auth-forms.test.tsx` | формы входа и регистрации: `email_not_confirmed` с повторной отправкой, регистрация без автовхода и состояние «Проверьте почту» |

## 3. E2E (Playwright)

```bash
cd frontend
npx playwright install chromium   # браузер, один раз
npx playwright test               # то же, что npm run e2e
```

Конфигурация — `frontend/playwright.config.ts`: `testDir: './e2e'`, один воркер,
`baseURL: http://127.0.0.1:5173`, проект `chromium`, `reducedMotion: 'reduce'`, трейс и
скриншот только при падении. Playwright сам поднимает dev-сервер
(`npm run dev -- --host 127.0.0.1 --port 5173`) и переиспользует уже запущенный, если
он есть.

Сценарии: `e2e/assistant-wizard.spec.ts` (создание ассистента) и
`e2e/broadcast.spec.ts` (рассылка). Оба работают на моках: `e2e/helpers/api.ts`
перехватывает запросы к API через `page.route` и отдаёт подготовленные ответы, поэтому
backend для e2e не нужен.

## 4. Что покрыто, а что нет

Покрыто:

- контракты REST API: коды ответов, формат ошибок, права ролей на каждом маршруте;
- идемпотентность вебхука, ветки обработки сообщений, эскалация и тегирование;
- разметка ответов в Telegram: markdown → HTML и разбивка сообщений длиннее 4096
  символов на части с закрытыми тегами;
- приоритет ключей LLM, fallback по порогу релевантности;
- лимиты базы знаний, парсинг всех поддерживаемых форматов, индексация и очистка;
- заявки клиентов: инструмент `create_lead` в диалоге, заявка из сценария, guard против
  ложных обещаний, карточка без кнопок и статус `done`, статусы доставки и API панели;
- инструменты модулей и запись через консультанта: доступность только у включённого модуля,
  диспатч вызовов и лимит шагов, эскалация после двух сбоев подряд, свободные слоты и удержание
  из БД, идемпотентный повтор, типизированные ошибки, гашение ложных обещаний гардом записи;
- проверка чека «Записей»: правила суммы, получателя и дат, перебор vision-моделей и PDF,
  попытки и снятие записи, ручной разбор (`receipt_review`) и ручное принятие чека с причиной;
- конструктор ответов: схема v1 и валидатор графа, публикация и откат версии, активация и
  приоритет, классификатор интентов на моке LLM (порог, кэш, таймаут), движок сценария,
  Fallback-нода, сбор заявки и передача оператору в pipeline Telegram, лимиты и read-only;
- локальный валидатор холста и движок тест-чата (vitest);
- чистка токенов и реактивация (cron-задачи вызываются напрямую);
- аудит-журнал и его доступ, scopes API-ключей, обязательное подтверждение email,
  целостность архивов модулей, гарды диалога (включая `strict_mode = false` и регенерацию
  без инструментов), откат `UnitOfWork` при ошибке `commit()`, `503` вебхука при
  недоступной очереди, сериализация миграций модулей на SQLite и повторная установка после
  `failed`, пагинация списков;
- валидация форм и ключевые компоненты интерфейса;
- два пользовательских сценария в браузере.

Не покрыто:

- реальные Telegram Bot API, SMTP, Qdrant и LLM: в тестах они замоканы, поэтому ошибки
  формата ответа провайдера и сетевые особенности ловятся только на staging;
- миграции на PostgreSQL: CI прогоняет цикл Alembic на SQLite, отличия диалектов
  (например, поведение enum и индексов) остаются за пределами проверок;
- ветка `pg_advisory_lock` в `apply_module_migrations_async` (сериализация миграций
  модулей на PostgreSQL с `lock_timeout`) не выполняется в тестах: на SQLite проверяется
  только `asyncio.Lock` процесса, поэтому поведение advisory-lock и таймаута блокировки
  проверяется на staging;
- e2e идёт на моках API — реальная интеграция панели с backend в CI не проверяется;
- сценарии в реальном Telegram: сборка → публикация → активация → диалог → fallback в базе
  знаний проверены юнит- и интеграционными тестами с подменённым Telegram-клиентом, но не
  живым ботом;
- AI-генерация черновиков и «применить к ассистенту» проверены на моке LLM (backend) и на
  мапперах с хуками (vitest); каталог заготовок, панель генерации и применение к боту не покрыты
  e2e;
- нагрузка холста на лимитном числе нод (100) и задержка классификатора на живой модели;
- нагрузка, конкурентность и лимиты Telegram (429 при массовой рассылке);
- восстановление из резервной копии;
- порогов покрытия кода нет (`coverage` есть в dev-зависимостях, но CI её не считает).

## 5. CI

`.github/workflows/ci.yml` — GitHub Actions, четыре параллельных джоба (`backend`,
`frontend`, `secrets`, `docker`), у каждого `timeout-minutes: 10`; при новом пуше в ту же
ветку предыдущий прогон отменяется.

**backend** (`working-directory: backend`):

1. `astral-sh/setup-uv` с `python-version: 3.12` и кэшем по `backend/uv.lock`;
2. `uv sync --frozen`;
3. `uv run ruff check .` и `uv run ruff format --check .`;
4. `uv run mypy app` — проверка типов;
5. `uv run pytest -q`;
6. проверка миграций на SQLite: `alembic upgrade head` → `alembic downgrade base` →
   `alembic upgrade head`.

Окружение джоба задано фиктивными значениями: `APP_ENV=ci`, `DATABASE_URL` на
`sqlite+aiosqlite`, адреса-заглушки `https://telegram.invalid` и `https://llm.invalid/v1`.
Настоящие секреты в CI не используются.

**frontend** (`working-directory: frontend`):

1. `actions/setup-node` с Node.js 24 и кэшем по `frontend/package-lock.json`;
2. `npm ci`;
3. `npm run lint`, `npm run typecheck`, `npm run test`, `npm run build`;
4. версия Playwright берётся из `package-lock.json`, браузеры кэшируются в
   `~/.cache/ms-playwright`;
5. `npx playwright install --with-deps chromium` и `npm run e2e`.

**secrets** — скан утечек `gitleaks/gitleaks-action@v2` по всей истории (`fetch-depth: 0`)
с конфигом `.gitleaks.toml` (allowlist для поддельных токенов в тестовых фикстурах:
`backend/tests/`, `frontend/e2e/`, `frontend/src/test/`). Использует
`GITHUB_TOKEN`; настоящие секреты в репозиторий не попадают.

**docker** — сборка обоих образов без публикации (`docker/build-push-action` с
`push: false`):

- `backend/Dockerfile` с контекстом `backend/`;
- `frontend/Dockerfile` с контекстом `frontend/`.

Кэш слоёв — через GitHub Actions cache (`cache-from` / `cache-to: type=gha`), отдельный
scope на каждый образ. Образы в реестр не пушатся: джоб проверяет, что Dockerfile'ы
собираются.

PostgreSQL в CI не поднимается: backend-тесты и цикл миграций идут на SQLite, а
`test_billing_concurrency_pg.py` пропускается без `TEST_PG_URL` (см. раздел 4 и
[backlog.md](backlog.md)).

Кэши (uv, npm, браузеры Playwright, слои Docker) держат прогон в пределах лимита 10 минут.

## 6. Pre-commit

`.pre-commit-config.yaml`. Установка и запуск:

```bash
uvx pre-commit install
uvx pre-commit run --all-files
```

Хуки:

- `trailing-whitespace`, `end-of-file-fixer`, `check-yaml`, `check-added-large-files`
  (до 1024 КБ), `detect-private-key`;
- `ruff-check --fix` и `ruff-format` для файлов `backend/` с конфигом
  `backend/pyproject.toml`;
- `gitleaks` по всему репозиторию (`.gitleaks.toml` разрешает поддельные токены в
  тестовых фикстурах);
- локальные `frontend-lint` (`npm --prefix frontend run lint`) и `frontend-typecheck`
  (`npm --prefix frontend run typecheck`).

Каталоги `docs/` и `openspec/` исключены из переформатирования: это текстовые артефакты,
которые правятся вручную.

## 7. Минимальный набор перед коммитом

```bash
make test          # backend
make lint          # backend
make mypy          # backend
npm --prefix frontend run lint
npm --prefix frontend run typecheck
npm --prefix frontend run test
```

Полный набор — как в CI: плюс `npm --prefix frontend run build` и `npm --prefix frontend run e2e`.
