"""Доставка ответа ассистента в Telegram: кнопки, эскалация и уведомления админам."""

import logging
from dataclasses import replace
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import TelegramError
from app.modules.assistants.models import Assistant
from app.modules.chat import repository as chat_repository
from app.modules.chat.escalation import TOOL_FAILURE_REASON, EscalationOutcome, notify_admins
from app.modules.chat.lead_guard import claims_lead_sent, has_substance, strip_lead_claims
from app.modules.chat.prompts import (
    HUMAN_TRANSFER_REPEAT_REPLY,
    HUMAN_TRANSFER_UNAVAILABLE,
    LEAD_NOT_DELIVERED_REPLY,
)
from app.modules.engagement.models import BotUser
from app.modules.orchestrator.dto import AssistantReply, ReplyPart
from app.modules.scenarios.runtime import CALLBACK_PREFIX
from app.modules.telegram.client import TelegramClientProtocol
from app.shared.cache import Cache
from app.shared.enums import Channel, LeadDeliveryStatus, MessageRole

logger = logging.getLogger(__name__)

CALLBACK_DATA_LIMIT = 64

# Карточка заявки ушла администраторам (хотя бы одному): текст сценария не правим.
LEAD_DELIVERED_STATUSES = (LeadDeliveryStatus.DELIVERED, LeadDeliveryStatus.PARTIAL)


async def deliver_reply(
    *,
    session: AsyncSession,
    assistant: Assistant,
    bot_user: BotUser,
    client: TelegramClientProtocol,
    chat_id: int,
    reply: AssistantReply,
    question: str,
    cache: Cache,
    settings: Settings,
) -> None:
    """Транспорт Telegram: уведомления, кнопки ноды и та же история, что и в других каналах."""
    parts = list(reply.parts)
    if reply.handoff:
        outcome = await notify_admins(
            client=client,
            assistant=assistant,
            bot_user=bot_user,
            question=question,
            reason="scenario_handoff",
            cache=cache,
            settings=settings,
        )
        if parts:
            # Кулдаун уже уведомил оператора раньше; молчание об этом не обещаем.
            parts[-1] = replace(
                parts[-1],
                text=escalation_reply_text(
                    outcome,
                    notified=parts[-1].text,
                    already=parts[-1].text,
                    unavailable=HUMAN_TRANSFER_UNAVAILABLE,
                ),
            )

    if reply.escalated and parts:
        reason = reply.escalation_reason or "human_request"
        outcome = await notify_admins(
            client=client,
            assistant=assistant,
            bot_user=bot_user,
            question=question,
            reason=reason,
            cache=cache,
            settings=settings,
        )
        # Сбой инструментов не перекладывает запись на человека: честный текст ответа
        # остаётся клиенту при любом исходе уведомления администраторов.
        tool_failure = reason == TOOL_FAILURE_REASON
        parts[-1] = replace(
            parts[-1],
            text=escalation_reply_text(
                outcome,
                notified=parts[-1].text,
                already=parts[-1].text if tool_failure else HUMAN_TRANSFER_REPEAT_REPLY,
                unavailable=parts[-1].text if tool_failure else HUMAN_TRANSFER_UNAVAILABLE,
            ),
        )

    parts = correct_lead_claim(parts, reply)
    for part in parts:
        # Кнопки модуля относятся к его собственной ноде, а не к ожидающей ввода.
        markup = (
            buttons_markup(part)
            if part.node_id == reply.awaiting_node_id or part.direct_buttons
            else None
        )
        await reply_text(session, client, chat_id, bot_user, part.text, reply_markup=markup)


def correct_lead_claim(parts: list[ReplyPart], reply: AssistantReply) -> list[ReplyPart]:
    """Карточку заявки доставили не все админы — сценарий не должен утверждать обратное."""
    if reply.lead_id is None or reply.lead_delivery_status in LEAD_DELIVERED_STATUSES:
        return parts
    if not parts or not claims_lead_sent(parts[-1].text):
        return parts
    logger.warning(
        "Заявка %s: доставка администраторам — %s, текст сценария исправлен",
        reply.lead_id,
        reply.lead_delivery_status,
    )
    stripped = strip_lead_claims(parts[-1].text)
    # Остаток текста сценария сохраняем, но обещание заменяем честной оговоркой.
    if has_substance(stripped):
        parts[-1] = replace(parts[-1], text=f"{stripped}\n\n{LEAD_NOT_DELIVERED_REPLY}")
    else:
        parts[-1] = replace(parts[-1], text=LEAD_NOT_DELIVERED_REPLY)
    return parts


def escalation_reply_text(
    outcome: EscalationOutcome,
    *,
    notified: str,
    unavailable: str,
    already: str | None = None,
) -> str:
    """Текст пользователю по факту доставки: не обещаем передачу, которой не было."""
    if outcome.delivered:
        return notified
    if outcome.skip_reason == "cooldown":
        return already or notified
    logger.warning(
        "Эскалация: администратор не получил уведомление (%s), сообщаем о недоступности",
        outcome.skip_reason or "все отправки упали",
    )
    return unavailable


def buttons_markup(part: ReplyPart) -> dict[str, Any] | None:
    """Inline-кнопки с callback_data; слишком длинные id уходят в reply-клавиатуру.

    Кнопки сценария получают префикс `scn:`, кнопки модуля несут готовые данные.
    """
    if not part.buttons and not part.direct_buttons:
        return None
    inline = [
        [{"text": button.label, "callback_data": f"{CALLBACK_PREFIX}:{button.id}"}]
        for button in part.buttons
    ]
    inline += [
        [{"text": button.label, "callback_data": button.id}] for button in part.direct_buttons
    ]
    if all(len(row[0]["callback_data"]) <= CALLBACK_DATA_LIMIT for row in inline):
        return {"inline_keyboard": inline}
    return {
        "keyboard": [[{"text": button.label} for button in (*part.buttons, *part.direct_buttons)]],
        "resize_keyboard": True,
        "one_time_keyboard": True,
    }


async def reply_text(
    session: AsyncSession,
    client: TelegramClientProtocol,
    chat_id: int,
    bot_user: BotUser,
    text: str,
    *,
    reply_markup: dict[str, Any] | None = None,
) -> bool:
    try:
        await client.send_message(chat_id, text, reply_markup=reply_markup)
    except TelegramError as exc:
        if "blocked" in exc.message.lower():
            bot_user.is_blocked = True
            await session.commit()
        logger.warning("Telegram не доставил сообщение в чат %s", chat_id)
        return False
    return True


async def save_assistant_message(
    session: AsyncSession,
    assistant: Assistant,
    bot_user: BotUser,
    text: str,
    *,
    sources: list[dict] | None = None,
    is_fallback: bool = False,
    is_escalation: bool = False,
) -> None:
    external_user_id = str(bot_user.telegram_user_id)
    conversation = await chat_repository.get_or_create_conversation(
        session,
        assistant_id=assistant.id,
        channel=Channel.TELEGRAM,
        external_user_id=external_user_id,
        bot_user_id=bot_user.id,
    )
    await chat_repository.create_message(
        session,
        conversation_id=conversation.id,
        role=MessageRole.ASSISTANT,
        content=text,
        channel=Channel.TELEGRAM,
        external_user_id=external_user_id,
        sources=sources or [],
        is_fallback=is_fallback,
        is_escalation=is_escalation,
    )
    await session.commit()
