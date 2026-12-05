# Backend платформы Telegram AI-ассистентов

FastAPI + SQLAlchemy 2.0 (async) + Alembic, зависимости через `uv`.

## Запуск

```bash
uv sync                      # установка зависимостей (Python 3.12)
uv run alembic upgrade head  # миграции
uv run python -m app.cli seed-superadmin   # super-admin из SUPERADMIN_EMAIL/SUPERADMIN_PASSWORD
uv run uvicorn app.main:app --reload
```

`make seed` в корне репозитория делает то же самое.

## Проверки

```bash
uv run pytest -q
uv run ruff check app tests
uv run ruff format --check app tests
```

## Структура

- `app/core` — настройки, безопасность, шифрование секретов, БД, ошибки, логирование,
  RBAC, очередь задач (`queue.py`: arq в проде, заглушка без Redis).
- `app/shared` — схемы, пагинация, unit of work, конверты ответов, время, перечисления,
  миксины, `email/` (SMTP через aiosmtplib), `llm/` (OpenCode Go, эмбеддинги, тегирование),
  `vector/` (Qdrant: коллекция на Workspace, фильтр по `assistant_id`).
- `app/modules` — доменные модули: `auth`, `users`, `workspaces`, `assistants`,
  `knowledge`, `telegram`, `chat` (RAG-диалоги и эскалация), `engagement`
  (пользователи бота, теги, рассылки, реактивация).
- `app/workers` — arq-воркер: письма, индексация документов, обработка вебхуков,
  тегирование, рассылки; cron — очистка токенов и реактивация. Ретраи 3 раза.
- `alembic` — миграции; ревизии `0001_initial`, `0002_assistants_knowledge`,
  `0003_dialogues_engagement`.

## Конвенции

- Вся запись — в `app/modules/<module>/actions/<verb>_<entity>_action.py`, класс с
  единственным публичным методом `async def handle(...)`.
- Роутеры тонкие: схема запроса → action → схема ответа.
- Чтение — `service.py` / `repository.py` (асинхронные функции).
- Ошибки — доменные исключения из `app/core/errors.py`, формат ответа
  `{"error": {"code", "message", "details"}}`; коды файлов: `unsupported_file`,
  `file_too_large`, `file_corrupted`, `documents_limit_reached`.
- Секреты не логируются и не возвращаются: только маска вида `sk-…abcd`.
- Файлы (аватары, документы) лежат в `MEDIA_ROOT`, аватары раздаются по `/media/...`.
