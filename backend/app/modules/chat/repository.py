"""История диалогов по каналам, сообщения и журнал запросов."""

import logging
import time
from typing import Any
from uuid import UUID

from sqlalchemy import Select, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.chat.models import Conversation, GuardEvent, Message, RequestLog
from app.shared.enums import Channel, MessageRole, RequestStatus

logger = logging.getLogger(__name__)


async def _find_conversation(
    session: AsyncSession,
    *,
    assistant_id: UUID,
    channel: Channel,
    external_user_id: str,
) -> Conversation | None:
    return await session.scalar(
        select(Conversation).where(
            Conversation.assistant_id == assistant_id,
            Conversation.channel == channel,
            Conversation.external_user_id == external_user_id,
        )
    )


async def get_or_create_conversation(
    session: AsyncSession,
    *,
    assistant_id: UUID,
    channel: Channel,
    external_user_id: str,
    bot_user_id: UUID | None = None,
) -> Conversation:
    """Диалог определяется ассистентом, каналом и внешним идентификатором пользователя.

    Параллельные запросы могут не найти диалог одновременно: тогда вставка упирается
    в уникальный ключ, savepoint откатывается и мы берём диалог, созданный соседом.
    """
    conversation = await _find_conversation(
        session, assistant_id=assistant_id, channel=channel, external_user_id=external_user_id
    )
    if conversation is not None:
        return conversation
    conversation = Conversation(
        assistant_id=assistant_id,
        channel=channel,
        external_user_id=external_user_id,
        bot_user_id=bot_user_id,
    )
    try:
        async with session.begin_nested():
            session.add(conversation)
    except IntegrityError:
        existing = await _find_conversation(
            session, assistant_id=assistant_id, channel=channel, external_user_id=external_user_id
        )
        if existing is None:
            raise
        return existing
    await session.flush()
    return conversation


async def recent_messages(
    session: AsyncSession, conversation_id: UUID, limit: int
) -> list[Message]:
    rows = await session.scalars(
        select(Message)
        .where(Message.conversation_id == conversation_id)
        .order_by(Message.created_at.desc(), Message.id.desc())
        .limit(limit)
    )
    return list(reversed(rows.all()))


async def create_message(
    session: AsyncSession,
    *,
    conversation_id: UUID,
    role: MessageRole,
    content: str,
    channel: Channel,
    external_user_id: str,
    sources: list[dict] | None = None,
    tool_context: list[dict] | None = None,
    is_fallback: bool = False,
    is_escalation: bool = False,
) -> Message:
    message = Message(
        conversation_id=conversation_id,
        role=role,
        content=content,
        sources=sources or [],
        tool_context=tool_context or None,
        is_fallback=is_fallback,
        is_escalation=is_escalation,
        channel=channel,
        external_user_id=external_user_id,
    )
    session.add(message)
    await session.flush()
    return message


async def messages_for_bot_user(
    session: AsyncSession, bot_user_id: UUID, limit: int
) -> list[Message]:
    conversation = await session.scalar(
        select(Conversation).where(Conversation.bot_user_id == bot_user_id)
    )
    if conversation is None:
        return []
    rows = await session.scalars(
        select(Message)
        .where(Message.conversation_id == conversation.id)
        .order_by(Message.created_at.desc(), Message.id.desc())
        .limit(limit)
    )
    return list(reversed(rows.all()))


async def history_dicts(
    session: AsyncSession, conversation_id: UUID, limit: int
) -> list[dict[str, Any]]:
    messages = await recent_messages(session, conversation_id, limit)
    history: list[dict[str, Any]] = []
    for message in messages:
        if message.role not in (MessageRole.USER, MessageRole.ASSISTANT):
            continue
        item: dict[str, Any] = {"role": message.role.value, "content": message.content}
        if message.role is MessageRole.ASSISTANT and message.tool_context:
            item["tool_context"] = message.tool_context
        history.append(item)
    return history


async def create_request_log(session: AsyncSession, **fields) -> RequestLog:
    log = RequestLog(**fields)
    session.add(log)
    await session.flush()
    return log


def elapsed_ms(started: float) -> int:
    """Длительность запроса от `time.monotonic()` до текущего момента."""
    return int((time.monotonic() - started) * 1000)


async def mark_request_failed(
    session: AsyncSession,
    log: RequestLog,
    *,
    error_code: str,
    error_message: str,
    started: float,
) -> None:
    """Журнал фиксирует отказ без списания: общий механизм для всех каналов."""
    log.status = RequestStatus.FAILED
    log.error_code = error_code
    log.error_message = error_message[:500]
    log.duration_ms = elapsed_ms(started)
    try:
        await session.commit()
    except Exception:  # сессия могла остаться в нерабочем состоянии
        logger.warning("Не удалось обновить журнал запроса %s после ошибки", log.id, exc_info=True)
        await session.rollback()


async def mark_request_succeeded(
    session: AsyncSession, log: RequestLog, *, answer: str, started: float
) -> None:
    """Журнал фиксирует успешный ответ и длительность; запись закрывает транзакцию."""
    log.status = RequestStatus.SUCCEEDED
    log.answer = answer
    log.duration_ms = elapsed_ms(started)
    await session.commit()


async def get_request_log(session: AsyncSession, log_id: UUID) -> RequestLog | None:
    return await session.get(RequestLog, log_id)


def request_logs_stmt(
    assistant_id: UUID,
    *,
    channel: Channel | None = None,
    status: RequestStatus | None = None,
) -> Select:
    stmt = select(RequestLog).where(RequestLog.assistant_id == assistant_id)
    if channel is not None:
        stmt = stmt.where(RequestLog.channel == channel)
    if status is not None:
        stmt = stmt.where(RequestLog.status == status)
    return stmt.order_by(RequestLog.created_at.desc())


async def create_guard_event(
    session: AsyncSession,
    *,
    assistant_id: UUID,
    kind: str,
    reason: str,
    snippet: str,
) -> GuardEvent:
    """Срабатывание страховки ассистента: вход (`in`) или ответ модели (`out`)."""
    event = GuardEvent(assistant_id=assistant_id, kind=kind, reason=reason, snippet=snippet)
    session.add(event)
    await session.flush()
    return event


def guard_events_stmt(assistant_id: UUID, limit: int) -> Select:
    return (
        select(GuardEvent)
        .where(GuardEvent.assistant_id == assistant_id)
        .order_by(GuardEvent.created_at.desc())
        .limit(limit)
    )
