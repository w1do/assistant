"""Удаление документа: вектора и файл."""

from pathlib import Path

from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.knowledge import repository
from app.modules.knowledge.models import Document
from app.modules.knowledge.storage import delete_stored_file
from app.shared.unit_of_work import UnitOfWork
from app.shared.vector.base import VectorStore


class DeleteDocumentAction:
    def __init__(self, session: AsyncSession, *, vector_store: VectorStore) -> None:
        self._session = session
        self._vector_store = vector_store

    async def handle(self, *, document: Document) -> None:
        await self._vector_store.delete_document(document.workspace_id, document.id)
        async with UnitOfWork(self._session):
            await repository.delete_document(self._session, document)
        delete_stored_file(Path(document.storage_path))
