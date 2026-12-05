"""Переиндексация документа: сброс статуса и повторная задача."""

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.queue import JobQueue, safe_enqueue
from app.modules.knowledge.models import Document
from app.shared.enums import DocumentStatus
from app.shared.unit_of_work import UnitOfWork
from app.shared.vector.base import VectorStore
from app.workers.jobs import JOB_INDEX_DOCUMENT


class ReindexDocumentAction:
    def __init__(
        self,
        session: AsyncSession,
        *,
        queue: JobQueue,
        vector_store: VectorStore,
    ) -> None:
        self._session = session
        self._queue = queue
        self._vector_store = vector_store

    async def handle(self, *, document: Document) -> Document:
        await self._vector_store.delete_document(document.workspace_id, document.id)
        async with UnitOfWork(self._session):
            document.status = DocumentStatus.UPLOADED
            document.progress = 0
            document.chunks_count = 0
            document.error_message = None
            await self._session.flush()
        await safe_enqueue(self._queue, JOB_INDEX_DOCUMENT, str(document.id))
        return document
