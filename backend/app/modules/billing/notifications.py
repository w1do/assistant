"""Уведомления владельцу ассистента: нулевой баланс аккаунта."""

import logging

from app.core.config import Settings
from app.core.errors import TelegramError
from app.modules.assistants.models import Assistant
from app.modules.telegram.client import TelegramClientProtocol
from app.shared.cache import Cache

logger = logging.getLogger(__name__)

BALANCE_EXHAUSTED_TEXT = (
    "💳 Баланс аккаунта исчерпан: ассистент «{name}» не отвечает пользователям.\n"
    "Пополните баланс в панели, чтобы возобновить ответы."
)


def no_funds_cache_key(assistant: Assistant) -> str:
    return f"billing:no-funds:{assistant.workspace_id}"


async def notify_balance_exhausted(
    *,
    client: TelegramClientProtocol,
    assistant: Assistant,
    cache: Cache | None,
    settings: Settings,
) -> list[int]:
    """Пишет администраторам ассистента; повторные уведомления глушит кулдаун на аккаунт."""
    if cache is not None:
        allowed = await cache.set_if_absent(
            no_funds_cache_key(assistant),
            "1",
            settings.billing_no_funds_notify_hours * 3600,
        )
        if not allowed:
            logger.info(
                "Баланс аккаунта %s исчерпан: уведомление пропущено, кулдаун ещё действует",
                assistant.workspace_id,
            )
            return []

    text = BALANCE_EXHAUSTED_TEXT.format(name=assistant.name)
    delivered: list[int] = []
    for admin_id in assistant.admin_ids:
        try:
            await client.send_message(admin_id, text)
        except TelegramError as exc:
            logger.warning(
                "Баланс ассистента %s: администратор %s не получил уведомление: %s",
                assistant.id,
                admin_id,
                exc.message,
            )
        else:
            delivered.append(admin_id)
    return delivered
