"""Запросы к таблице документов."""

from uuid import UUID

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.knowledge.models import Document
from app.shared.enums import DocumentStatus


def documents_stmt(workspace_id: UUID, assistant_id: UUID):
    return (
        select(Document)
        .where(
            Document.workspace_id == workspace_id,
            Document.assistant_id == assistant_id,
        )
        .order_by(Document.created_at.asc())
    )


async def count_for_assistant(session: AsyncSession, assistant_id: UUID) -> int:
    return int(
        await session.scalar(
            select(func.count()).select_from(Document).where(Document.assistant_id == assistant_id)
        )
        or 0
    )


async def get_document(
    session: AsyncSession,
    *,
    workspace_id: UUID,
    assistant_id: UUID,
    document_id: UUID,
) -> Document | None:
    return await session.scalar(
        select(Document).where(
            Document.id == document_id,
            Document.workspace_id == workspace_id,
            Document.assistant_id == assistant_id,
        )
    )


async def list_documents_for_assistant(session: AsyncSession, assistant_id: UUID) -> list[Document]:
    result = await session.scalars(
        select(Document)
        .where(Document.assistant_id == assistant_id)
        .order_by(Document.created_at.asc())
    )
    return list(result.all())


async def create_document(session: AsyncSession, **fields) -> Document:
    document = Document(**fields)
    session.add(document)
    await session.flush()
    return document


async def delete_document(session: AsyncSession, document: Document) -> None:
    await session.delete(document)
    await session.flush()


async def delete_documents_for_assistant(session: AsyncSession, assistant_id: UUID) -> None:
    await session.execute(delete(Document).where(Document.assistant_id == assistant_id))
    await session.flush()


async def counts_for_assistants(
    session: AsyncSession, assistant_ids: list[UUID]
) -> dict[UUID, int]:
    if not assistant_ids:
        return {}
    rows = await session.execute(
        select(Document.assistant_id, func.count())
        .where(Document.assistant_id.in_(assistant_ids))
        .group_by(Document.assistant_id)
    )
    return {assistant_id: int(count) for assistant_id, count in rows.all()}


async def list_documents_for_workspace(session: AsyncSession, workspace_id: UUID) -> list[Document]:
    result = await session.scalars(select(Document).where(Document.workspace_id == workspace_id))
    return list(result.all())


async def count_indexed_for_workspace(session: AsyncSession, workspace_id: UUID) -> int:
    """Сколько документов Workspace реально лежит в индексе (статус ready)."""
    return int(
        await session.scalar(
            select(func.count())
            .select_from(Document)
            .where(
                Document.workspace_id == workspace_id,
                Document.status == DocumentStatus.READY,
            )
        )
        or 0
    )


async def delete_documents_for_workspace(session: AsyncSession, workspace_id: UUID) -> None:
    await session.execute(delete(Document).where(Document.workspace_id == workspace_id))
    await session.flush()
