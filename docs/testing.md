# Тесты и проверки

Что и как проверяется в проекте, какие команды запускать и что остаётся вне покрытия.
Смежные документы: [architecture.md](architecture.md), [deployment.md](deployment.md),
[operations.md](operations.md).

## 1. Backend

Тесты лежат в `backend/tests`, запускаются из `backend/`:

```bash
cd backend && uv run pytest -q     # то же, что make test из корня
```

Сейчас это **228 тестов**. Настройки pytest — в `backend/pyproject.toml`:
`asyncio_mode = "auto"`, `testpaths = ["tests"]`, `pythonpath = ["."]`. Из них **70** относятся
к конструктору ответов: `tests/test_scenarios.py` (27), `tests/test_scenario_engine.py` (11),
`tests/test_scenario_classifier.py` (11), `tests/test_scenario_telegram.py` (8),
`tests/test_scenario_generation.py` (9), `tests/test_scenario_limits.py` (4).

Как устроено окружение (`backend/tests/conftest.py`):

- база — SQLite в памяти через `aiosqlite` (`create_async_engine` + `StaticPool`), схема
  создаётся из метаданных моделей;
- приложение собирается настоящим `create_app()` и общается с тестами через
  `httpx.AsyncClient` с `ASGITransport` — то есть запросы проходят реальный стек
  FastAPI: роутеры, зависимости, RBAC, обработчики ошибок;
- подменяются только внешние границы, через `dependency_overrides`: `FakeVectorStore`
  вместо Qdrant, `FakeEmbedder` и `FakeChat` вместо LLM, фабрика клиента Telegram,
  `FakeEmailSender` вместо SMTP, `FakeCache` вместо Redis, очередь задач-заглушка.

| Файл | Что проверяет |
|---|---|
| `test_auth.py` | регистрация, вход, ротация refresh, выход, `/me` |
| `test_auth_iteration2.py` | сид супер-администратора, подтверждение email, публичная карточка приглашения |
| `test_rbac.py` | матрица ролей и формат ошибок |
| `test_workspaces.py` | создание Workspace, настройки, роли, участники, приглашения |
| `test_workspace_cleanup.py` | удаление Workspace: webhook'и, файлы, коллекция Qdrant |
| `test_assistants.py` | CRUD ассистента, токен, webhook, дублирование, аватар, RBAC |
| `test_documents.py` | загрузка, лимиты, парсинг, индексация, удаление, RBAC |
| `test_chat_pipeline.py` | тест-чат и проверка доставки: пайплайн, fallback, права |
| `test_leads_chat.py` | заявки из свободного диалога: вызов инструмента `create_lead`, неполные данные, `partial` как доставка, полный провал с честным текстом |
| `test_leads_scenario.py` | заявка из сценария и правка ложного обещания, когда карточка не дошла |
| `test_leads_callback.py` | кнопки карточки: подтверждение, отклонение, повторное нажатие, не администратор |
| `test_leads_guard.py` | guard ответа: вырезание утверждений о передаче без инструмента, вопросы и предложения не трогаются |
| `test_leads_api.py` | маршруты заявок: поля списка, фильтры по статусу и доставке, карточка, заявка другого ассистента |
| `test_telegram_webhook.py` | секрет вебхука, идемпотентность, диалоги, эскалация, теги |
| `test_telegram_formatting.py` | markdown → HTML Telegram, текст без разметки, разбивка сообщений длиннее 4096 символов |
| `test_telegram_client_base_url.py` | подстановка `base_url` клиента Telegram: адрес прокси в `/bot<token>/<method>`, хвостовой слеш, значение по умолчанию в `Settings` |
| `test_engagement.py` | пользователи бота, теги, сообщения, рассылки |
| `test_llm_resolver.py` | приоритет ключей LLM: Workspace → глобальный → `llm_not_configured` |
| `test_rate_limit.py` | rate limit и ретраи клиента Telegram |
| `test_reactivation_cleanup.py` | реактивация молчащих пользователей и очистка токенов |
| `test_scenarios.py` | JSON-схема v1 и её лимиты, чтение документа без версии схемы как v1, отказ незнакомой версии, валидатор графа, CRUD, публикация версии и откат, активация с приоритетом, права редактора, изоляция Workspace |
| `test_scenario_engine.py` | движок: старт, кнопки, «продолжить сразу», ветка по смыслу через matcher, тупики, сбор заявки, TTL состояния, Fallback-старт |
| `test_scenario_classifier.py` | классификатор на моке LLM: приоритет против уверенности, tie-breaker, порог уверенности, кэш, таймаут и деградация, отсев черновиков и выключенных сценариев |
| `test_scenario_telegram.py` | сценарии в pipeline Telegram: ответ вместо RAG, Fallback-нода, кнопка собирает заявку и передаёт оператору, истёкшее состояние уходит в базу знаний |
| `test_scenario_generation.py` | каталог заготовок без LLM, ретраи и отказ генерации, лимиты нод и генераций, применение черновика к боту, права администратора |
| `test_scenario_limits.py` | лимиты сценариев и нод (`409`), read-only при понижении лимита, лимит генераций |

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

Юнит-тесты — **85 тестов** в 16 файлах, окружение `jsdom`
(`frontend/vitest.config.ts`: `setupFiles: ['./src/test/setup.ts']`,
`restoreMocks: true`, алиас `@` → `src`). Из них **53** — конструктор ответов (восемь файлов:
`src/features/scenarios` и `src/entities/scenario`).

| Файл | Что проверяет |
|---|---|
| `src/shared/api/http-client.test.ts` | HTTP-клиент: заголовки, разбор ошибок, обновление сессии |
| `src/features/assistants/schemas.test.ts` | валидация формы ассистента |
| `src/features/assistants/ui/create-assistant-wizard.test.tsx` | шаги мастера создания ассистента |
| `src/features/knowledge/lib/validate-files.test.ts` | проверка файлов перед загрузкой |
| `src/features/knowledge/ui/document-uploader.test.tsx` | компонент загрузки документов |
| `src/features/engagement/schemas.test.ts` | валидация рассылки |
| `src/features/engagement/lib/user-filters.test.ts` | фильтры списка пользователей бота |
| `src/features/engagement/ui/assistant-broadcasts-panel.test.tsx` | панель рассылок |
| `src/features/leads/ui/leads-panel.test.tsx` | панель заявок: клиент, услуга, статус и ошибка доставки, подсказка «не заданы администраторы», скрытие кнопок решений от редактора, повторная отправка карточки |
| `src/entities/scenario/mappers.test.ts` | мапперы сценария и AI-генерации: черновик, граф, предупреждения, попытки, заготовка с промптом, результат применения к ассистенту, признак read-only |
| `src/features/scenarios/lib/builder-graph.test.ts` | граф конструктора: роли нод из `meta`, выходы кнопок, режимы связей, сохранение без потерь |
| `src/features/scenarios/lib/graph-issues.test.ts` | локальный валидатор холста, предупреждения, слияние с замечаниями сервера, переход к ноде |
| `src/features/scenarios/lib/scenario-errors.test.ts` | тексты ошибок сценариев: лимит генераций, нод и сценариев из `details`, режим только чтения, причина отказа модели |
| `src/features/scenarios/lib/test-chat-engine.test.ts` | локальный движок тест-чата: кнопки, «продолжить сразу», ветка по смыслу, цикл, конец ветки |
| `src/features/scenarios/hooks.test.tsx` | хуки AI-генерации: каталог заготовок, отправка промпта и разбор ответа с предупреждениями, применение черновика к ассистенту |
| `src/features/scenarios/ui/scenario-canvas.test.tsx` | холст: стартовая нода, панель проверки, переход к проблеме, открытие тест-чата |
| `src/features/scenarios/ui/scenario-test-chat.test.tsx` | тест-чат: стартовая нода, нажатие кнопки, свободное сообщение, сброс |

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
  ложных обещаний, кнопки решения администратора, статусы доставки и API панели;
- конструктор ответов: схема v1 и валидатор графа, публикация и откат версии, активация и
  приоритет, классификатор интентов на моке LLM (порог, кэш, таймаут), движок сценария,
  Fallback-нода, сбор заявки и передача оператору в pipeline Telegram, лимиты и read-only;
- локальный валидатор холста и движок тест-чата (vitest);
- чистка токенов и реактивация (cron-задачи вызываются напрямую);
- валидация форм и ключевые компоненты интерфейса;
- два пользовательских сценария в браузере.

Не покрыто:

- реальные Telegram Bot API, SMTP, Qdrant и LLM: в тестах они замоканы, поэтому ошибки
  формата ответа провайдера и сетевые особенности ловятся только на staging;
- миграции на PostgreSQL: CI прогоняет цикл Alembic на SQLite, отличия диалектов
  (например, поведение enum и индексов) остаются за пределами проверок;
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

`.github/workflows/ci.yml` — GitHub Actions, два параллельных джоба, у каждого
`timeout-minutes: 10`; при новом пуше в ту же ветку предыдущий прогон отменяется.

**backend** (`working-directory: backend`):

1. `astral-sh/setup-uv` с `python-version: 3.12` и кэшем по `backend/uv.lock`;
2. `uv sync --frozen`;
3. `uv run ruff check .` и `uv run ruff format --check .`;
4. `uv run pytest -q`;
5. проверка миграций на SQLite: `alembic upgrade head` → `alembic downgrade base` →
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

Кэши (uv, npm, браузеры Playwright) держат прогон в пределах лимита 10 минут.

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
npm --prefix frontend run lint
npm --prefix frontend run typecheck
npm --prefix frontend run test
```

Полный набор — как в CI: плюс `npm --prefix frontend run build` и `npm --prefix frontend run e2e`.
