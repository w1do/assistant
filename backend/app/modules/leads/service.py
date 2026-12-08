"""Чтение заявок и решение администратора по кнопкам карточки в Telegram."""

import logging
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import NotFoundError, TelegramError
from app.modules.assistants.models import Assistant
from app.modules.leads import repository
from app.modules.leads.delivery import (
    CALLBACK_APPROVE,
    CALLBACK_DECLINE,
    CALLBACK_PREFIX,
    LEAD_ALREADY_DECIDED_ANSWER,
    LEAD_CONFIRMED_CLIENT,
    LEAD_DECIDED_ANSWER,
    LEAD_DECLINED_CLIENT,
    LEAD_NOT_ADMIN_ANSWER,
    LEAD_NOT_FOUND_ANSWER,
    card_text,
    client_chat_id,
    decision_text,
)
from app.modules.leads.models import Lead
from app.modules.telegram.client import TelegramClient
from app.shared.enums import LeadStatus
from app.shared.unit_of_work import UnitOfWork

logger = logging.getLogger(__name__)


async def get_lead_or_404(session: AsyncSession, *, assistant_id: UUID, lead_id: UUID) -> Lead:
    lead = await repository.get_lead(session, assistant_id=assistant_id, lead_id=lead_id)
    if lead is None:
        raise NotFoundError("Заявка не найдена")
    return lead


def parse_callback(data: str) -> tuple[str, UUID] | None:
    """`lead:appr:<uuid>` → (решение, заявка); чужие данные и битый id — `None`."""
    parts = data.split(":", 2)
    if len(parts) != 3 or parts[0] != CALLBACK_PREFIX:
        return None
    action = parts[1]
    if action not in {CALLBACK_APPROVE, CALLBACK_DECLINE}:
        return None
    try:
        return action, UUID(parts[2])
    except ValueError:
        return None


def is_admin(assistant: Assistant, user_id: int) -> bool:
    for admin_id in assistant.admin_ids or []:
        try:
            if int(admin_id) == user_id:
                return True
        except (TypeError, ValueError):
            continue
    return False


async def handle_callback(
    *,
    session: AsyncSession,
    assistant: Assistant,
    client: TelegramClient,
    callback: dict[str, Any],
    data: str,
) -> None:
    """Кнопка карточки: решает только администратор, повторное нажатие ничего не меняет."""
    callback_id = callback.get("id")
    parsed = parse_callback(data)
    if parsed is None:
        return
    action, lead_id = parsed
    user_id = _user_id(callback)
    if user_id is None:
        return

    lead = await repository.get_lead(session, assistant_id=assistant.id, lead_id=lead_id)
    if lead is None:
        await _answer(client, callback_id, LEAD_NOT_FOUND_ANSWER)
        return
    if not is_admin(assistant, user_id):
        logger.warning("Заявка %s: решение пытался принять не администратор %s", lead.id, user_id)
        await _answer(client, callback_id, LEAD_NOT_ADMIN_ANSWER)
        return
    if lead.status != LeadStatus.NEW:
        await _answer(client, callback_id, LEAD_ALREADY_DECIDED_ANSWER)
        return

    approved = action == CALLBACK_APPROVE
    async with UnitOfWork(session):
        lead.status = LeadStatus.CONFIRMED if approved else LeadStatus.DECLINED
        lead.decided_by = user_id
    await _edit_card(client, assistant, lead, callback, approved=approved, decided_by=user_id)
    await _answer(client, callback_id, LEAD_DECIDED_ANSWER)
    await _notify_client(client, lead, approved=approved)


async def _edit_card(
    client: TelegramClient,
    assistant: Assistant,
    lead: Lead,
    callback: dict[str, Any],
    *,
    approved: bool,
    decided_by: int,
) -> None:
    """Снимает кнопки и дописывает итог; если карточку не отредактировать — шлёт итог."""
    message = callback.get("message")
    chat = message.get("chat") if isinstance(message, dict) else None
    chat_id = chat.get("id") if isinstance(chat, dict) else None
    message_id = message.get("message_id") if isinstance(message, dict) else None
    text = (
        f"{card_text(lead, assistant=assistant)}\n\n"
        f"{decision_text(lead, approved=approved, decided_by=decided_by)}"
    )
    if isinstance(chat_id, int) and isinstance(message_id, int):
        try:
            # Пустая inline-клавиатура убирает кнопки: без поля Telegram их сохраняет.
            await client.edit_message_text(
                chat_id, message_id, text, reply_markup={"inline_keyboard": []}
            )
            return
        except TelegramError as exc:
            logger.warning(
                "Заявка %s: карточка %s не отредактирована: %s", lead.id, message_id, exc.message
            )
    if isinstance(chat_id, int):
        try:
            await client.send_message(chat_id, decision_text(lead, approved=approved))
        except TelegramError as exc:
            logger.warning(
                "Заявка %s: итог не отправлен в чат %s: %s", lead.id, chat_id, exc.message
            )


async def _notify_client(client: TelegramClient, lead: Lead, *, approved: bool) -> None:
    """Короткое уведомление клиенту в Telegram; другие каналы берут статус из API."""
    chat_id = client_chat_id(lead)
    if chat_id is None:
        return
    text = LEAD_CONFIRMED_CLIENT if approved else LEAD_DECLINED_CLIENT
    try:
        await client.send_message(chat_id, text)
    except TelegramError as exc:
        logger.warning(
            "Заявка %s: клиент в чате %s не получил уведомление: %s",
            lead.id,
            chat_id,
            exc.message,
        )


async def _answer(client: TelegramClient, callback_id: Any, text: str | None) -> None:
    if not isinstance(callback_id, str):
        return
    try:
        await client.answer_callback_query(callback_id, text)
    except TelegramError:
        logger.debug("Не удалось погасить callback_query %s", callback_id)


def _user_id(callback: dict[str, Any]) -> int | None:
    user = callback.get("from")
    if not isinstance(user, dict) or user.get("is_bot"):
        return None
    user_id = user.get("id")
    return user_id if isinstance(user_id, int) else None
