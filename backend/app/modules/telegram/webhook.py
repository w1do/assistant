"""Регистрация и снятие Telegram webhook для ассистента."""

from urllib.parse import urlsplit
from uuid import UUID

from app.core.config import Settings
from app.core.errors import TelegramError
from app.modules.assistants.models import Assistant
from app.modules.telegram.client import TelegramClientProtocol
from app.shared.enums import WebhookStatus

ALLOWED_UPDATES = ["message", "edited_message", "callback_query"]
MAX_ERROR_LENGTH = 500
PROXY_CONFLICT_MESSAGE = (
    "TELEGRAM_WEBHOOK_BASE_URL указывает на прокси Bot API, а не на API приложения: "
    "вебхук зарегистрирован на чужой адрес"
)


def webhook_url(assistant_id: UUID, settings: Settings) -> str:
    base = settings.telegram_webhook_base_url.strip().rstrip("/")
    return f"{base}/api/v1/telegram/webhook/{assistant_id}"


def host_of(address: str) -> str:
    """Хост адреса без схемы и порта; пустая строка, если адрес не разбирается."""
    try:
        return (urlsplit(address.strip()).hostname or "").lower()
    except ValueError:
        return ""


async def configure_webhook(
    client: TelegramClientProtocol, assistant: Assistant, settings: Settings
) -> None:
    """Регистрирует webhook и сверяет регистрацию с Telegram; ошибка не роняет запрос."""
    base = settings.telegram_webhook_base_url.strip()
    if not base:
        assistant.webhook_status = WebhookStatus.ERROR
        assistant.webhook_error = "TELEGRAM_WEBHOOK_BASE_URL не задан: webhook не зарегистрирован"
        return

    # Прокси Bot API принимает setWebhook на любой адрес, поэтому совпадение хостов
    # webhook и API означает регистрацию на чужой адрес, а не на наш API.
    proxy_host = host_of(settings.telegram_api_base_url)
    if proxy_host and host_of(base) == proxy_host:
        assistant.webhook_status = WebhookStatus.ERROR
        assistant.webhook_error = PROXY_CONFLICT_MESSAGE
        return

    expected_url = webhook_url(assistant.id, settings)
    try:
        await client.set_webhook(
            expected_url,
            secret_token=assistant.webhook_secret,
            allowed_updates=ALLOWED_UPDATES,
        )
        info = await client.get_webhook_info()
    except TelegramError as exc:
        assistant.webhook_status = WebhookStatus.ERROR
        assistant.webhook_error = exc.message[:MAX_ERROR_LENGTH]
        return

    # Telegram отвечает 200 на setWebhook при любом url, поэтому регистрацию подтверждает
    # только getWebhookInfo: пустой или чужой url означает, что апдейты уходят не к нам.
    url_problem = ""
    if not info.url:
        url_problem = "Telegram не подтвердил адрес вебхука: getWebhookInfo вернул пустой url"
    elif info.url != expected_url:
        url_problem = f"Telegram зарегистрировал другой адрес вебхука: {info.url}"

    if url_problem:
        assistant.webhook_status = WebhookStatus.ERROR
        problems = [url_problem]
        if info.last_error_message:
            problems.append(f"последняя ошибка доставки: {info.last_error_message}")
        assistant.webhook_error = "; ".join(problems)[:MAX_ERROR_LENGTH]
        return

    assistant.webhook_status = WebhookStatus.OK
    assistant.webhook_error = (
        info.last_error_message[:MAX_ERROR_LENGTH] if info.last_error_message else None
    )


async def remove_webhook(client: TelegramClientProtocol, assistant: Assistant) -> None:
    """Снимает webhook перед удалением/деактивацией; ошибка не блокирует действие."""
    try:
        await client.delete_webhook()
    except TelegramError:
        assistant.webhook_status = WebhookStatus.ERROR
        assistant.webhook_error = "Не удалось снять webhook в Telegram"
        return
    assistant.webhook_status = WebhookStatus.NONE
    assistant.webhook_error = None
