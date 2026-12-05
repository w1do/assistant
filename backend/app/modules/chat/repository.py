"""История диалогов: беседа на пользователя и сообщения."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.chat.models import Conversation, Message
from app.shared.enums import MessageRole


async def get_or_create_conversation(
    session: AsyncSession, *, assistant_id: UUID, bot_user_id: UUID
) -> Conversation:
    conversation = await session.scalar(
        select(Conversation).where(Conversation.bot_user_id == bot_user_id)
    )
    if conversation is not None:
        return conversation
    conversation = Conversation(assistant_id=assistant_id, bot_user_id=bot_user_id)
    session.add(conversation)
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
    sources: list[dict] | None = None,
    is_fallback: bool = False,
    is_escalation: bool = False,
) -> Message:
    message = Message(
        conversation_id=conversation_id,
        role=role,
        content=content,
        sources=sources or [],
        is_fallback=is_fallback,
        is_escalation=is_escalation,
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
) -> list[dict[str, str]]:
    messages = await recent_messages(session, conversation_id, limit)
    return [
        {"role": message.role.value, "content": message.content}
        for message in messages
        if message.role in (MessageRole.USER, MessageRole.ASSISTANT)
    ]
