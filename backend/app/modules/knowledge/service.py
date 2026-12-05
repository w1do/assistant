"""Сериализация документа для ответов API."""

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import NotFoundError
from app.modules.knowledge import repository
from app.modules.knowledge.models import Document
from app.modules.knowledge.schemas import DocumentRead


def document_read(document: Document) -> DocumentRead:
    return DocumentRead(
        id=document.id,
        assistant_id=document.assistant_id,
        workspace_id=document.workspace_id,
        filename=document.filename,
        content_type=document.content_type,
        ext=document.ext,
        size_bytes=document.size_bytes,
        status=document.status,
        error_message=document.error_message,
        chunks_count=document.chunks_count,
        progress=document.progress,
        created_at=document.created_at,
    )


async def get_document_or_404(
    session: AsyncSession,
    *,
    workspace_id: UUID,
    assistant_id: UUID,
    document_id: UUID,
) -> Document:
    document = await repository.get_document(
        session,
        workspace_id=workspace_id,
        assistant_id=assistant_id,
        document_id=document_id,
    )
    if document is None:
        raise NotFoundError("Документ не найден")
    return document
