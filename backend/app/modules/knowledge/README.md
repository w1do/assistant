# База знаний

Документы ассистента: загрузка (PDF, DOCX, TXT, MD, CSV, HTML), проверка формата и
сигнатуры, лимит 20 файлов по 20 МБ, асинхронная индексация.

- Парсеры (`parsers/`): pypdf с номерами страниц, python-docx, plain/md/csv, HTML.
- Чанкинг (`chunking.py`): окна ~800 токенов с перекрытием 15%, границы по абзацам.
- Эмбеддинги — OpenCode Go (`app/shared/llm`), ключ Workspace → глобальный ключ.
- Qdrant (`app/shared/vector/qdrant_store.py`): коллекция `ws_{workspace_id}`,
  payload с `assistant_id`, `document_id`, страницей и номером чанка; поиск всегда
  фильтруется по `assistant_id`.
- Индексация выполняется arq-задачей `index_document`: статусы
  uploaded → processing → ready/error, прогресс 0–100, ретраи 3 раза.

Эндпоинты под `/api/v1/workspaces/{workspace_id}/assistants/{assistant_id}/documents`:
список, загрузка (multipart, несколько файлов), карточка, удаление, `reindex`.
Права: editor и выше.
