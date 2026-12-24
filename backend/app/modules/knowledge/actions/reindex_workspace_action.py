"""Полная переиндексация базы знаний Workspace: новая коллекция и все документы заново."""

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.queue import JobQueue, safe_enqueue
from app.modules.knowledge import repository
from app.modules.workspaces.models import Workspace
from app.shared.enums import DocumentStatus
from app.shared.unit_of_work import UnitOfWork
from app.shared.vector.base import VectorStore
from app.workers.jobs import JOB_INDEX_DOCUMENT


class ReindexWorkspaceAction:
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

    async def handle(self, *, workspace: Workspace) -> int:
        """Удаляет коллекцию целиком, сбрасывает документы и ставит задачи индексации.

        Запрос не ждёт эмбеддингов: документы обрабатывает воркер. Сигнатура индекса
        обнуляется и запишется заново при первой успешной индексации.
        """
        await self._vector_store.delete_collection(workspace.id)
        documents = await repository.list_documents_for_workspace(self._session, workspace.id)
        async with UnitOfWork(self._session):
            for document in documents:
                document.status = DocumentStatus.UPLOADED
                document.progress = 0
                document.chunks_count = 0
                document.error_message = None
            workspace.embedding_index_signature = None
            workspace.embedding_index_model = None
            workspace.embedding_index_dim = None
            await self._session.flush()
        for document in documents:
            await safe_enqueue(self._queue, JOB_INDEX_DOCUMENT, str(document.id))
        return len(documents)
