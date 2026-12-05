# Telegram

- `client.py` — клиент Bot API на httpx: `getMe`, `setWebhook` с `secret_token` и
  `allowed_updates`, `deleteWebhook`, `sendMessage`, `sendChatAction`. Ретраи на 429/5xx
  с учётом `retry_after`, таймауты; токен не попадает в логи и тексты исключений.
- `webhook.py` — регистрация и снятие webhook; при пустом `TELEGRAM_WEBHOOK_BASE_URL`
  карточка получает `webhook_status=error`, ассистент сохраняется.
- `handler.py` — обработка обновлений: `/start`, текст через RAG-пайплайн,
  прочие типы — вежливый отказ, `my_chat_member` kicked → `is_blocked`, эскалация
  администраторам, тегирование после каждого 5-го сообщения.
- `router.py` — `POST /api/v1/telegram/webhook/{assistant_id}`: сравнение
  `X-Telegram-Bot-Api-Secret-Token` (constant-time), идемпотентность по `update_id`
  (`processed_updates`), ответ 200 сразу, обработка — задача arq `handle_update`.

Диалоги и история — в `modules/chat`, пользователи и рассылки — в `modules/engagement`.
