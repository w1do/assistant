"""Пользователи ботов, теги и рассылки."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.engagement.models import BotUser, Broadcast, BroadcastRecipient
from app.shared.enums import BroadcastRecipientStatus, BroadcastStatus


async def get_bot_user(
    session: AsyncSession, *, assistant_id: UUID, bot_user_id: UUID
) -> BotUser | None:
    return await session.scalar(
        select(BotUser).where(BotUser.id == bot_user_id, BotUser.assistant_id == assistant_id)
    )


async def get_by_telegram_id(
    session: AsyncSession, *, assistant_id: UUID, telegram_user_id: int
) -> BotUser | None:
    return await session.scalar(
        select(BotUser).where(
            BotUser.assistant_id == assistant_id,
            BotUser.telegram_user_id == telegram_user_id,
        )
    )


async def create_bot_user(session: AsyncSession, **fields) -> BotUser:
    bot_user = BotUser(**fields)
    session.add(bot_user)
    await session.flush()
    return bot_user


async def list_bot_users(
    session: AsyncSession,
    assistant_id: UUID,
    *,
    tag: str | None = None,
    search: str | None = None,
) -> list[BotUser]:
    """Список пользователей; тег фильтруется в Python (JSON-массивы в SQLite и PG)."""
    stmt = (
        select(BotUser)
        .where(BotUser.assistant_id == assistant_id)
        .order_by(BotUser.first_seen_at.desc())
    )
    if search:
        pattern = f"%{search.strip().lower()}%"
        conditions = [
            func.lower(BotUser.username).like(pattern),
            func.lower(BotUser.first_name).like(pattern),
            func.lower(BotUser.last_name).like(pattern),
        ]
        if search.strip().isdigit():
            conditions.append(BotUser.telegram_user_id == int(search.strip()))
        stmt = stmt.where(or_(*conditions))
    rows = list((await session.scalars(stmt)).all())
    if tag:
        normalized = tag.strip().lower()
        rows = [bot_user for bot_user in rows if normalized in _all_tags(bot_user)]
    return rows


def _all_tags(bot_user: BotUser) -> set[str]:
    return {
        str(tag).strip().lower()
        for tag in list(bot_user.tags or []) + list(bot_user.tags_manual or [])
        if str(tag).strip()
    }


async def collect_tags(session: AsyncSession, assistant_id: UUID) -> list[tuple[str, int]]:
    rows = list(
        (await session.scalars(select(BotUser).where(BotUser.assistant_id == assistant_id))).all()
    )
    counters: dict[str, int] = {}
    for bot_user in rows:
        for tag in _all_tags(bot_user):
            counters[tag] = counters.get(tag, 0) + 1
    return sorted(counters.items(), key=lambda item: (-item[1], item[0]))


async def tags_for_broadcast(
    session: AsyncSession, assistant_id: UUID, tag: str | None
) -> list[BotUser]:
    if tag is None:
        return list(
            (
                await session.scalars(
                    select(BotUser)
                    .where(BotUser.assistant_id == assistant_id)
                    .order_by(BotUser.first_seen_at.asc())
                )
            ).all()
        )
    return [
        bot_user
        for bot_user in await list_bot_users(session, assistant_id)
        if tag.strip().lower() in _all_tags(bot_user)
    ]


def broadcasts_stmt(assistant_id: UUID):
    return (
        select(Broadcast)
        .where(Broadcast.assistant_id == assistant_id)
        .order_by(Broadcast.created_at.desc())
    )


async def get_broadcast(
    session: AsyncSession, *, assistant_id: UUID, broadcast_id: UUID
) -> Broadcast | None:
    return await session.scalar(
        select(Broadcast).where(
            Broadcast.id == broadcast_id, Broadcast.assistant_id == assistant_id
        )
    )


async def get_last_active_broadcast(
    session: AsyncSession, assistant_id: UUID, *, since: datetime
) -> Broadcast | None:
    """Последняя рассылка, которая ещё может выполняться: failed и cancelled не блокируют."""
    return await session.scalar(
        select(Broadcast)
        .where(
            Broadcast.assistant_id == assistant_id,
            Broadcast.created_at >= since,
            Broadcast.status.notin_(
                [BroadcastStatus.CANCELLED, BroadcastStatus.DRAFT, BroadcastStatus.FAILED]
            ),
        )
        .order_by(Broadcast.created_at.desc())
    )


async def create_broadcast(
    session: AsyncSession,
    *,
    assistant_id: UUID,
    tag: str | None,
    text: str,
    created_by_id: UUID,
    recipients: list[BotUser],
) -> Broadcast:
    broadcast = Broadcast(
        assistant_id=assistant_id,
        tag=tag,
        text=text,
        status=BroadcastStatus.QUEUED,
        total=len(recipients),
        created_by_id=created_by_id,
    )
    session.add(broadcast)
    await session.flush()
    for bot_user in recipients:
        session.add(BroadcastRecipient(broadcast_id=broadcast.id, bot_user_id=bot_user.id))
    await session.flush()
    return broadcast


async def pending_recipients(
    session: AsyncSession, broadcast_id: UUID
) -> list[tuple[BroadcastRecipient, BotUser]]:
    rows = await session.execute(
        select(BroadcastRecipient, BotUser)
        .join(BotUser, BotUser.id == BroadcastRecipient.bot_user_id)
        .where(
            BroadcastRecipient.broadcast_id == broadcast_id,
            BroadcastRecipient.status == BroadcastRecipientStatus.PENDING,
        )
        .order_by(BroadcastRecipient.created_at.asc())
    )
    return list(rows.all())


async def delete_recipients(session: AsyncSession, broadcast_id: UUID) -> None:
    await session.execute(
        delete(BroadcastRecipient).where(BroadcastRecipient.broadcast_id == broadcast_id)
    )
    await session.flush()
