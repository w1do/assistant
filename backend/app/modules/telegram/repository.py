"""Идемпотентность вебхуков Telegram."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.telegram.models import ProcessedUpdate


async def is_processed(session: AsyncSession, assistant_id: UUID, update_id: int) -> bool:
    record = await session.scalar(
        select(ProcessedUpdate.id).where(
            ProcessedUpdate.assistant_id == assistant_id,
            ProcessedUpdate.update_id == update_id,
        )
    )
    return record is not None


async def mark_processed(session: AsyncSession, assistant_id: UUID, update_id: int) -> None:
    session.add(ProcessedUpdate(assistant_id=assistant_id, update_id=update_id))
    await session.flush()


async def delete_older_than(session: AsyncSession, before: datetime) -> int:
    result = await session.execute(
        delete(ProcessedUpdate).where(ProcessedUpdate.created_at < before)
    )
    await session.flush()
    return int(result.rowcount or 0)
