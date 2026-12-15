# Proposal

## Why
Сейчас база знаний ассистента — только загруженные файлы: документы парсятся, чанкуются и
ищутся в Qdrant по `assistant_id`. У части проектов знания уже лежат во внешнем сервисе
rag-search, и дублировать их загрузкой файлов неудобно: обслуживать копию и следить за её
актуальностью приходится вручную. Нужна вторая, внешняя база знаний по API, которую
администратор ассистента включает и настраивает из панели, а поиск в диалоге идёт сразу по
файловой и внешней базам, не складывая задержки, и не отказывает, если одна сторона
недоступна.

## What Changes
- Настройки внешней базы знаний на ассистенте: `external_kb_enabled` (`bool`, по умолчанию
  `false`), `external_kb_url`, `external_kb_project_id` (строки или `null`),
  `external_kb_api_key_encrypted` (шифрованный `SecretCipher` ключ, `null`). API отдаёт
  ключ только маской `api_key_masked`. Миграция Alembic `0014` после
  `0013_messages_tool_context`.
- Клиент rag-search: протокол `ExternalKnowledgeClient` и `RagSearchClient` на `httpx` в
  `backend/app/shared/rag_search/` (зависимость `RagSearchClientDep`); `POST {base}/search`
  с `X-Api-Key` и телом
  `{"project_id", "query", "limit"}`, проверка `GET {base}/projects/{project_id}`, таймаут
  `RAG_SEARCH_TIMEOUT_SECONDS` (по умолчанию 15 секунд). Используется `/search`, не `/context`.
- API модуля `knowledge` (маршруты документов не меняются):
  `GET .../external-knowledge` (участник), `PUT .../external-knowledge` (админ),
  `POST .../external-knowledge/check` (участник, всегда `200` с `{ok, status, message}`).
- Поиск в `ChatPipeline.answer`: при включённой и настроенной внешней базе локальный поиск
  (эмбеддинг, Qdrant, `RAG_TOP_K`, `SCORE_THRESHOLD`, локальный fallback) и внешний
  `POST /search` выполняются конкурентно; у `ChatSource` появляется `origin`
  (`local`/`external`). Объединение: локальные фрагменты, затем внешние по убыванию `score`;
  лимит `2 * RAG_TOP_K`; дедупликация текстов по нормализации с приоритетом локального;
  дедупликация источников по (`filename`, `page`) с максимальным `score`. При выключенной
  внешней базе поведение прежнее; ошибка, таймаут, предупреждение или пустой ответ одной
  стороны не роняют диалог.
- UI: во вкладке «База знаний» ассистента рядом с загрузкой и списком документов — секция
  «Внешняя база знаний»: тумблер, поля «Ссылка API», «Проект (project_id)», «API-ключ» с
  маской и очисткой, кнопка «Проверить подключение» с результатом; редактор — только
  просмотр и проверка. Файловая база знаний в UI не меняется.
- Тесты backend и frontend, документация: `docs/architecture.md`, `docs/api.md`,
  `CHANGELOG.md`.

## Capabilities

### New Capabilities
- `external-knowledge-base`: настройки внешней базы знаний на ассистенте, хранение и
  маскирование ключа, API настроек и проверки подключения, клиент rag-search, конкурентный
  поиск по двум базам, объединение и дедупликация, деградация, права и секция панели.

### Modified Capabilities
- `telegram-assistant` (#10): пайплайн ответа в `ChatPipeline.answer` получает второй
  источник знаний — внешнюю базу rag-search; поиск по файловой и внешней базам идёт
  конкурентно, источники помечаются `origin`, поведение при выключенной внешней базе
  остаётся прежним. Изменение действует во всех каналах пайплайна: тест-чат, Telegram и
  публичный API.

## Impact
- Backend: `backend/app/modules/assistants/` (model, schemas, service, actions), миграция
  `0014` после `0013_messages_tool_context`, `backend/app/modules/knowledge/` (router,
  schemas, service, actions), `backend/app/modules/chat/` (pipeline, schemas при
  необходимости), `backend/app/shared/rag_search/` (новый пакет), `backend/app/core/config.py`
  (`RAG_SEARCH_TIMEOUT_SECONDS`), `backend/tests/`.
- БД: колонки `assistants.external_kb_enabled`,
  `assistants.external_kb_url`, `assistants.external_kb_project_id`,
  `assistants.external_kb_api_key_encrypted`.
- Frontend: `frontend/src/pages/assistant.tsx`, `frontend/src/features/knowledge/`
  (секция внешней базы, схема, api, hooks, тесты).
- Документация: `docs/architecture.md`, `docs/api.md`, `CHANGELOG.md`, этот OpenSpec change.
