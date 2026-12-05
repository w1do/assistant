# Ассистенты

Telegram-бот внутри Workspace: карточка настроек, токен бота (шифруется Fernet),
webhook, аватар, дублирование, активация и деактивация.

Эндпоинты под `/api/v1/workspaces/{workspace_id}/assistants`:
список, создание, карточка, PATCH, удаление с `?confirm=true`, `duplicate`,
`activate`, `deactivate`, `validate-token`, `avatar`.

Права: owner/admin — запись, editor — только чтение. Один токен бота не может быть
привязан к двум ассистентам (проверка по `telegram_bot_id`).

Обработчик входящих сообщений Telegram (`/api/v1/telegram/webhook/{assistant_id}`)
появится вместе с диалогами в следующей итерации; webhook уже регистрируется в Telegram
с `secret_token`.
