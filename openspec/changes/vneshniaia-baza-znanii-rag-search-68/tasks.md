# Tasks

Статус: реализация, тесты и автоматические проверки 8.1–8.3 выполнены; пункты отмечены по
факту. Ручные проверки 8.4–8.5 в панели и на пилотном ассистенте оставлены `[ ]`.

## 1. Данные и миграция
- [x] 1.1 Добавить в `Assistant` (`backend/app/modules/assistants/models.py`) поля `external_kb_enabled` (`bool`, по умолчанию `false`), `external_kb_url`, `external_kb_project_id` (строки или `null`), `external_kb_api_key_encrypted` (шифрованный `SecretCipher` ключ, `null`).
- [x] 1.2 Сделать миграцию Alembic `0014_assistant_external_knowledge` после `0013_messages_tool_context`: четыре колонки в `assistants`, существующие ассистенты получают `external_kb_enabled = false` и `null` в остальных полях.
- [x] 1.3 Проверить `upgrade → downgrade → upgrade` на временном SQLite — цикл пройден.

## 2. API
- [x] 2.1 Добавить `GET /api/v1/workspaces/{workspace_id}/assistants/{assistant_id}/external-knowledge` с доступом `WorkspaceMember`; ответ `{enabled, url, project_id, api_key_masked}` без полного ключа.
- [x] 2.2 Добавить `PUT` того же адреса с доступом `WorkspaceAdmin`: непустой `api_key` заменяет и шифрует ключ, отсутствующий/пустой сохраняет прежний, `clear_api_key = true` очищает, пустые `url`/`project_id` становятся `null`, при `enabled = true` обязательны `url` (http/https с хостом), `project_id` и ключ; длины `url` — 512, `project_id` — 128, `api_key` — 512; одновременно новый ключ и `clear_api_key = true` — `422 validation_failed`.
- [x] 2.3 Добавить `POST .../external-knowledge/check` с доступом `WorkspaceMember`: опциональное тело `{url?, project_id?, api_key?}`, непереданные/пустые поля из сохранённых настроек, `200` с `{ok, status, message}`, статусы `ok`, `unauthorized` (`401`/`403`), `not_found` (`404`), `invalid_url`, `unavailable` (сеть/`5xx`), `timeout`, `not_configured`, `error`, сообщения на русском.
- [x] 2.4 Проверить права: редактор читает и проверяет, но `PUT` получает `403 forbidden`; чужой ассистент — `404 not_found`.

## 3. Клиент rag-search
- [x] 3.1 Добавить пакет `backend/app/shared/rag_search/`: протокол `ExternalKnowledgeClient`, клиент `RagSearchClient` на `httpx` и зависимость `RagSearchClientDep`.
- [x] 3.2 Реализовать `POST {base}/search` с заголовком `X-Api-Key` и телом `{"project_id", "query", "limit"}` (клиент обрезает `query` до 2000 символов и ограничивает `limit` 1–50), разбор ответа `{hits, warning}` и ошибок `{"detail": {"code", "message"}}`, включая `401 unauthorized`.
- [x] 3.3 Реализовать проверку `GET {base}/projects/{project_id}` с `X-Api-Key` и маппингом статусов проверки.
- [x] 3.4 Добавить настройку `RAG_SEARCH_TIMEOUT_SECONDS` (по умолчанию 15 секунд) и передать таймаут в клиент.
- [x] 3.5 Подключить клиент к `ChatPipeline` во всех путях: тест-чат, Telegram, публичный API; закрытие клиента — в lifespan backend и воркера.

## 4. Поиск в пайплайне
- [x] 4.1 В `ChatPipeline.answer` при включённой и настроенной внешней базе запускать локальный поиск (эмбеддинг, Qdrant по `assistant_id`, `RAG_TOP_K`, `SCORE_THRESHOLD`, локальный fallback) и внешний `POST /search` (`query` = вопрос, `project_id`, `limit = rag_top_k`) конкурентно.
- [x] 4.2 Добавить `origin` (`local`/`external`) в `ChatSource`; внешние хиты маппить: `filename = title` (пустой — `source_id`, затем «Внешняя база знаний»), `page` из `locator` (число, словарь с `page`/`page_number`/`страница`, строка или JSON-строка; нет — `null`), `score` округляется.
- [x] 4.3 Объединять результаты: локальные (релевантные или fallback) первыми, затем внешние по убыванию `score`; общий лимит `2 * RAG_TOP_K`; дедупликация текстов по нормализации (trim, пробелы, `lower`) с приоритетом локального; источники по (`filename`, `page`) с максимальным `score` в порядке фрагментов; контекст промпта — тексты оставшихся фрагментов.
- [x] 4.4 Изолировать деградацию: при выключенной внешней базе поведение прежнее; пустой ответ, `warning`, ошибка или таймаут одной стороны не роняют диалог, вторая сторона работает; ошибка локального поиска (в том числе эмбеддера) также изолируется; ошибки логируются без ключей и секретов; при недешифруемом ключе внешняя база не используется.
- [x] 4.5 Реализовать правило `fallback`: `false`, если есть хотя бы один внешний фрагмент; иначе действует локальный fallback.

## 5. UI
- [x] 5.1 Во вкладке «База знаний» ассистента (`frontend/src/pages/assistant.tsx`, `frontend/src/features/knowledge/`) рядом с загрузкой и списком документов добавить секцию «Внешняя база знаний»: тумблер включения, поля «Ссылка API», «Проект (project_id)», «API-ключ», кнопка «Проверить подключение» с результатом.
- [x] 5.2 Форма на `react-hook-form` + `zod`, уведомления через `sonner`; после сохранения ключ показывается только маской, пустое поле ключа не меняет сохранённый, есть «Очистить сохранённый ключ».
- [x] 5.3 Реализовать для редактора режим только просмотра и проверки без сохранения и изменения настроек.
- [x] 5.4 Не менять файловую базу знаний в UI: загрузка, список, удаление и переиндексация документов работают как прежде.

## 6. Тесты
- [x] 6.1 Backend: сохранение настроек, маскирование ключа, сохранение ключа при пустом `api_key`, очистка `clear_api_key`, валидация при `enabled = true` (`backend/tests/test_external_knowledge.py`).
- [x] 6.2 Backend: проверка подключения по статусам и всегда `200`; переопределения и локальная валидация (`not_configured`, `invalid_url`).
- [x] 6.3 Backend: RBAC — редактор читает и проверяет, но не меняет; чужой ассистент — `404`.
- [x] 6.4 Backend: клиент rag-search на `httpx.MockTransport` — `/search`, `/projects/{project_id}`, заголовок `X-Api-Key`, ошибки, таймаут, обрезка `query`/`limit`.
- [x] 6.5 Backend: одновременный локальный и внешний поиск, объединение и порядок источников (`test_pipeline_searches_local_and_external_concurrently`).
- [x] 6.6 Backend: дедупликация текстов и источников, лимит `2 * RAG_TOP_K`, приоритет локального фрагмента, маппинг `locator` (`test_pipeline_deduplicates_sources_by_filename_and_page`).
- [x] 6.7 Backend: деградация одной стороны (ошибка, таймаут, пустой ответ, `warning`), ошибка локального поиска, `fallback`.
- [x] 6.8 Backend: выключенная внешняя база — прежнее поведение и прежние источники; тест-чат использует внешнюю базу.
- [x] 6.9 Frontend: форма, тумблер, маска и очистка ключа, результат проверки подключения (`external-knowledge-section.test.tsx`).
- [x] 6.10 Frontend: режим редактора без сохранения и изменения; тест редактора проверяет отсутствие `PUT`.

## 7. Документация
- [x] 7.1 `docs/architecture.md`: вторая база знаний, настройки на ассистенте, конкурентный поиск, объединение и дедупликация, деградация, таймаут, шифрованное хранение ключа.
- [x] 7.2 `docs/api.md`: эндпоинты внешней базы знаний, роли, тела, ответы, ошибки, статусы проверки, контракт rag-search.
- [x] 7.3 `CHANGELOG.md`: запись в `## [Unreleased]` / `### Added`.
- [x] 7.4 `openspec/changes/vneshniaia-baza-znanii-rag-search-68/`: proposal, design, tasks, spec delta.
- [x] 7.5 Сверить документацию с итоговыми именами файлов, классов, полей и статусов; поправить расхождения.

## 8. Проверка
- [x] 8.1 Backend: `make lint` и `make test` — 774 passed, 7 skipped.
- [x] 8.2 Frontend: `npm run lint && npm run typecheck && npm run test && npm run build` — 50 файлов, 249 тестов, сборка успешна.
- [x] 8.3 Миграции: `alembic upgrade head && alembic downgrade base && alembic upgrade head` — на SQLite успешно.
- [ ] 8.4 Ручная проверка в панели: сохранение настроек, маска ключа, «Проверить подключение», источники в тест-чате, режим редактора.
- [ ] 8.5 Ручная проверка деградации на пилотном ассистенте: неверный ключ или недоступный URL не роняют ответ, локальная база продолжает работать.
