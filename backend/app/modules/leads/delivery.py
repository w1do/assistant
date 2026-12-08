"""Карточка заявки для администраторов и доставка её ботом ассистента.

Карточка уходит в личные сообщения всем `assistant.admin_ids` — тем же адресатам,
что у эскалации чата и записей модуля. Ошибка Telegram не поднимается: заявка уже
сохранена, сбой доставки логируется и остаётся в `delivery_errors`, а администратор
может повторить отправку из панели.
"""

import logging
from dataclasses import dataclass, field
from typing import Any

from app.core.config import get_settings
from app.core.crypto import get_cipher
from app.core.errors import TelegramError
from app.modules.assistants.models import Assistant
from app.modules.leads.models import Lead
from app.modules.telegram.client import TelegramClient
from app.modules.telegram.deps import BotClientFactory, TelegramClientFactory
from app.shared.enums import Channel, LeadDeliveryStatus, LeadSource, LeadStatus
from app.shared.time import utcnow

logger = logging.getLogger(__name__)

CALLBACK_PREFIX = "lead"
CALLBACK_APPROVE = "appr"
CALLBACK_DECLINE = "decl"
CONFIRM_LABEL = "✅ Подтвердить"
DECLINE_LABEL = "❌ Отклонить"
CARD_TITLE = "🆕 Новая заявка"
CONFIRMED_TITLE = "✅ Заявка подтверждена"
DECLINED_TITLE = "❌ Заявка отклонена"
LEAD_CONFIRMED_CLIENT = "Заявка подтверждена — администратор свяжется с вами."
LEAD_DECLINED_CLIENT = "Заявка отклонена. Если понадобится помощь — напишите, оформим новую заявку."
LEAD_NOT_ADMIN_ANSWER = "Решение по заявке принимает администратор."
LEAD_ALREADY_DECIDED_ANSWER = "Заявка уже обработана."
LEAD_NOT_FOUND_ANSWER = "Заявка не найдена."
LEAD_DECIDED_ANSWER = "Готово."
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
) -> TelegramClient | None:
    """Клиент бота ассистента; без токена отправлять некому — `None`."""
    token = get_cipher().decrypt_or_none(assistant.bot_token_encrypted)
    if not token:
        logger.warning("Заявка: у ассистента %s нет токена бота", assistant.id)
        return None
    return (factory or default_factory())(token)


def card_keyboard(lead: Lead) -> dict[str, Any]:
    """Кнопки решения: callback_data `lead:appr:<uuid>` / `lead:decl:<uuid>` (46 знаков)."""
    return {
        "inline_keyboard": [
            [
                {
                    "text": CONFIRM_LABEL,
                    "callback_data": f"{CALLBACK_PREFIX}:{CALLBACK_APPROVE}:{lead.id}",
                },
                {
                    "text": DECLINE_LABEL,
                    "callback_data": f"{CALLBACK_PREFIX}:{CALLBACK_DECLINE}:{lead.id}",
                },
            ]
        ]
    }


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


def decision_text(lead: Lead, *, approved: bool, decided_by: int | None = None) -> str:
    """Итог решения: карточка остаётся в чате администратора без кнопок."""
    lines = [CONFIRMED_TITLE if approved else DECLINED_TITLE]
    if lead.client_name:
        lines.append(f"Клиент: {lead.client_name}")
    if lead.contact:
        lines.append(f"Контакт: {lead.contact}")
    if decided_by is not None:
        lines.append(f"Решение принял администратор {decided_by}")
    return "\n".join(lines)


def client_chat_id(lead: Lead) -> int | None:
    """Чат клиента в Telegram: у остальных каналов уведомление шлёт сам канал."""
    if lead.channel != Channel.TELEGRAM:
        return None
    try:
        return int(lead.external_user_id)
    except (TypeError, ValueError):
        return None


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
    markup = card_keyboard(lead) if lead.status == LeadStatus.NEW else None
    for admin_id in admin_ids:
        try:
            await client.send_message(admin_id, text, reply_markup=markup)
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
