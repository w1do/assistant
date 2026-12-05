"""Регистрация и снятие Telegram webhook для ассистента."""

from uuid import UUID

from app.core.config import Settings
from app.core.errors import TelegramError
from app.modules.assistants.models import Assistant
from app.modules.telegram.client import TelegramClient
from app.shared.enums import WebhookStatus

ALLOWED_UPDATES = ["message", "edited_message", "callback_query"]


def webhook_url(assistant_id: UUID, settings: Settings) -> str:
    base = settings.telegram_webhook_base_url.strip().rstrip("/")
    return f"{base}/api/v1/telegram/webhook/{assistant_id}"


async def configure_webhook(
    client: TelegramClient, assistant: Assistant, settings: Settings
) -> None:
    """Регистрирует webhook; ошибка сохраняется в карточке и не роняет запрос."""
    if not settings.telegram_webhook_base_url.strip():
        assistant.webhook_status = WebhookStatus.ERROR
        assistant.webhook_error = "TELEGRAM_WEBHOOK_BASE_URL не задан: webhook не зарегистрирован"
        return
    try:
        await client.set_webhook(
            webhook_url(assistant.id, settings),
            secret_token=assistant.webhook_secret,
            allowed_updates=ALLOWED_UPDATES,
        )
    except TelegramError as exc:
        assistant.webhook_status = WebhookStatus.ERROR
        assistant.webhook_error = exc.message[:500]
        return
    assistant.webhook_status = WebhookStatus.OK
    assistant.webhook_error = None


async def remove_webhook(client: TelegramClient, assistant: Assistant) -> None:
    """Снимает webhook перед удалением/деактивацией; ошибка не блокирует действие."""
    try:
        await client.delete_webhook()
    except TelegramError:
        assistant.webhook_status = WebhookStatus.ERROR
        assistant.webhook_error = "Не удалось снять webhook в Telegram"
        return
    assistant.webhook_status = WebhookStatus.NONE
    assistant.webhook_error = None
