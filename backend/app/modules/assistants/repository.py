"""Запросы к таблице ассистентов."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.assistants.models import Assistant


def assistants_stmt(workspace_id: UUID):
    return (
        select(Assistant)
        .where(Assistant.workspace_id == workspace_id)
        .order_by(Assistant.created_at.asc())
    )


async def get_assistant(
    session: AsyncSession, *, workspace_id: UUID, assistant_id: UUID
) -> Assistant | None:
    return await session.scalar(
        select(Assistant).where(
            Assistant.id == assistant_id, Assistant.workspace_id == workspace_id
        )
    )


async def get_by_telegram_bot_id(session: AsyncSession, telegram_bot_id: int) -> Assistant | None:
    return await session.scalar(
        select(Assistant).where(Assistant.telegram_bot_id == telegram_bot_id)
    )


async def create_assistant(session: AsyncSession, **fields) -> Assistant:
    assistant = Assistant(**fields)
    session.add(assistant)
    await session.flush()
    return assistant


async def delete_assistant(session: AsyncSession, assistant: Assistant) -> None:
    await session.delete(assistant)
    await session.flush()


async def list_for_workspace(session: AsyncSession, workspace_id: UUID) -> list[Assistant]:
    result = await session.scalars(select(Assistant).where(Assistant.workspace_id == workspace_id))
    return list(result.all())


async def delete_assistants_for_workspace(session: AsyncSession, workspace_id: UUID) -> None:
    from sqlalchemy import delete

    await session.execute(delete(Assistant).where(Assistant.workspace_id == workspace_id))
    await session.flush()
