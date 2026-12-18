"""Карточка заявки для администраторов и доставка её ботом ассистента.

Карточка уходит в личные сообщения всем `assistant.admin_ids` — тем же адресатам,
что у эскалации чата и записей модуля. Ошибка Telegram не поднимается: заявка уже
сохранена, сбой доставки логируется и остаётся в `delivery_errors`, а администратор
может повторить отправку из панели.

Карточка информационная: кнопок у неё нет, статус заявки меняется в панели.
"""

import logging
from dataclasses import dataclass, field

from app.core.config import get_settings
from app.core.crypto import get_cipher
from app.core.errors import TelegramError
from app.modules.assistants.models import Assistant
from app.modules.leads.models import Lead
from app.modules.telegram.client import TelegramClientProtocol
from app.modules.telegram.deps import BotClientFactory, TelegramClientFactory
from app.shared.enums import Channel, LeadDeliveryStatus, LeadSource
from app.shared.time import utcnow

logger = logging.getLogger(__name__)

# Префикс кнопок старой карточки: такие нажатия гасим ответом, а не обрабатываем.
CALLBACK_PREFIX = "lead"
CALLBACK_STALE_ANSWER = "Кнопка больше не действует."
CARD_TITLE = "🆕 Новая заявка"
NO_ADMINS_ERROR = "у ассистента не заданы администраторы"
NO_TOKEN_ERROR = "у ассистента нет токена бота"
MAX_ERROR_LENGTH = 300
SOURCE_LABELS = {
    LeadSource.CHAT: "диалог",
    LeadSource.SCENARIO: "сценарий",
}
CHANNEL_LABELS = {
    Channel.TELEGRAM: "Telegram",
    Channel.API: "API",
    Channel.AVITO: "Авито",
    Channel.MAX: "MAX",
}


@dataclass
class DeliveryOutcome:
    """Кто из администраторов получил карточку и что ответил Telegram."""

    delivered: list[int] = field(default_factory=list)
    failed: list[dict] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return bool(self.delivered)


def default_factory() -> TelegramClientFactory:
    """Фабрика клиентов бота для фоновых вызовов; в тестах подменяется."""
    return BotClientFactory(get_settings())


def client_for(
    assistant: Assistant, factory: TelegramClientFactory | None = None
) -> TelegramClientProtocol | None:
    """Клиент бота ассистента; без токена отправлять некому — `None`."""
    token = get_cipher().decrypt_or_none(assistant.bot_token_encrypted)
    if not token:
        logger.warning("Заявка: у ассистента %s нет токена бота", assistant.id)
        return None
    return (factory or default_factory())(token)


def card_text(lead: Lead, *, assistant: Assistant | None = None) -> str:
    """Текст карточки: клиент, контакт, услуга, удобное время и остальные поля."""
    lines = [CARD_TITLE]
    if assistant is not None:
        lines.append(f"Ассистент: {assistant.name}")
    lines.append(f"Клиент: {lead.client_name or 'не указан'}")
    lines.append(f"Контакт: {lead.contact or 'не указан'}")
    lines.append(f"Услуга: {lead.service or 'не указана'}")
    if lead.preferred_time:
        lines.append(f"Удобное время: {lead.preferred_time}")
    if lead.comment:
        lines.append(f"Комментарий: {lead.comment[:1000]}")
    lines.append(
        f"Источник: {SOURCE_LABELS.get(lead.source, lead.source)}"
        f" · {CHANNEL_LABELS.get(lead.channel, lead.channel)}"
    )
    extra = [
        f"{key}: {value}" for key, value in (lead.details or {}).items() if value not in (None, "")
    ]
    if extra:
        lines.append(f"Дополнительно: {'; '.join(extra)[:1000]}")
    return "\n".join(lines)


def _apply(
    lead: Lead,
    *,
    status: LeadDeliveryStatus,
    delivered: list[int],
    failed: list[dict],
) -> None:
    lead.delivery_status = status
    lead.delivered_count = len(delivered)
    lead.delivery_errors = list(failed)
    lead.delivered_at = utcnow() if delivered else None


async def deliver_lead(
    lead: Lead,
    *,
    assistant: Assistant,
    factory: TelegramClientFactory | None = None,
) -> DeliveryOutcome:
    """Отправляет карточку каждому администратору и пишет итог в поля заявки.

    Коммит делает вызывающий: результат доставки сохраняется той же транзакцией.
    """
    outcome = DeliveryOutcome()
    admin_ids: list[int] = []
    for admin_id in assistant.admin_ids or []:
        try:
            admin_ids.append(int(admin_id))
        except (TypeError, ValueError):
            logger.warning("Заявка %s: id администратора %r не число", lead.id, admin_id)
    if not admin_ids:
        logger.warning("Заявка %s: у ассистента %s не заданы admin_ids", lead.id, assistant.id)
        _apply(
            lead,
            status=LeadDeliveryStatus.NO_ADMINS,
            delivered=[],
            failed=[{"chat_id": None, "error": NO_ADMINS_ERROR}],
        )
        return outcome

    client = client_for(assistant, factory)
    if client is None:
        _apply(
            lead,
            status=LeadDeliveryStatus.FAILED,
            delivered=[],
            failed=[{"chat_id": None, "error": NO_TOKEN_ERROR}],
        )
        return outcome

    text = card_text(lead, assistant=assistant)
    for admin_id in admin_ids:
        try:
            await client.send_message(admin_id, text)
        except TelegramError as exc:
            logger.warning(
                "Заявка %s: администратор %s не получил карточку (ассистент %s): %s",
                lead.id,
                admin_id,
                assistant.id,
                exc.message,
            )
            outcome.failed.append({"chat_id": admin_id, "error": exc.message[:MAX_ERROR_LENGTH]})
        except Exception:  # неожиданный сбой одной отправки не должен терять заявку
            logger.exception(
                "Заявка %s: сбой отправки администратору %s (ассистент %s)",
                lead.id,
                admin_id,
                assistant.id,
            )
            outcome.failed.append({"chat_id": admin_id, "error": "сбой отправки"})
        else:
            outcome.delivered.append(admin_id)

    if not outcome.delivered:
        status = LeadDeliveryStatus.FAILED
    elif outcome.failed:
        status = LeadDeliveryStatus.PARTIAL
    else:
        status = LeadDeliveryStatus.DELIVERED
    _apply(lead, status=status, delivered=outcome.delivered, failed=outcome.failed)
    logger.info(
        "Заявка %s: карточка доставлена администраторам %s, статус %s",
        lead.id,
        outcome.delivered,
        status,
    )
    return outcome
