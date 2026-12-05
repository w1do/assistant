"""Загрузка документов: валидация, лимиты, сохранение и постановка индексации."""

import asyncio
from pathlib import Path
from uuid import uuid4

from fastapi import UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.errors import (
    BadRequestError,
    DocumentsLimitReachedError,
    FileCorruptedError,
    FileTooLargeError,
)
from app.core.queue import JobQueue, safe_enqueue
from app.modules.assistants.models import Assistant
from app.modules.knowledge import repository
from app.modules.knowledge.models import Document
from app.modules.knowledge.storage import MAX_DOCUMENT_BYTES, save_document_file
from app.modules.knowledge.validation import (
    MAX_DOCUMENTS_PER_ASSISTANT,
    ensure_parseable,
    normalize_extension,
    validate_signature,
)
from app.modules.users.models import User
from app.modules.workspaces.models import Workspace
from app.shared.enums import DocumentStatus
from app.shared.unit_of_work import UnitOfWork
from app.workers.jobs import JOB_INDEX_DOCUMENT

DEFAULT_CONTENT_TYPES = {
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "txt": "text/plain",
    "md": "text/markdown",
    "csv": "text/csv",
    "html": "text/html",
}


class UploadDocumentsAction:
    def __init__(
        self,
        session: AsyncSession,
        *,
        settings: Settings | None = None,
        queue: JobQueue | None = None,
    ) -> None:
        self._session = session
        self._settings = settings or get_settings()
        self._queue = queue

    async def handle(
        self,
        *,
        workspace: Workspace,
        assistant: Assistant,
        uploader: User,
        files: list[UploadFile],
    ) -> list[Document]:
        if not files:
            raise BadRequestError("Не переданы файлы")
        prepared = [await self._prepare(upload) for upload in files]

        existing = await repository.count_for_assistant(self._session, assistant.id)
        if existing + len(prepared) > MAX_DOCUMENTS_PER_ASSISTANT:
            raise DocumentsLimitReachedError(
                f"На ассистента можно загрузить не более {MAX_DOCUMENTS_PER_ASSISTANT} документов"
            )

        media_root = Path(self._settings.media_root)
        saved_paths: list[Path] = []
        documents: list[Document] = []
        try:
            async with UnitOfWork(self._session):
                for filename, extension, content_type, data in prepared:
                    document_id = uuid4()
                    path = save_document_file(
                        media_root,
                        workspace_id=workspace.id,
                        document_id=document_id,
                        extension=extension,
                        data=data,
                    )
                    saved_paths.append(path)
                    await asyncio.to_thread(ensure_parseable, path, extension)
                    documents.append(
                        await repository.create_document(
                            self._session,
                            id=document_id,
                            assistant_id=assistant.id,
                            workspace_id=workspace.id,
                            filename=filename,
                            content_type=content_type,
                            ext=extension,
                            size_bytes=len(data),
                            status=DocumentStatus.UPLOADED,
                            chunks_count=0,
                            progress=0,
                            storage_path=str(path),
                            uploaded_by_id=uploader.id,
                        )
                    )
        except Exception:
            for path in saved_paths:
                path.unlink(missing_ok=True)
            raise

        for document in documents:
            await safe_enqueue(self._queue, JOB_INDEX_DOCUMENT, str(document.id))
        return documents

    @staticmethod
    async def _prepare(upload: UploadFile) -> tuple[str, str, str, bytes]:
        filename = Path(upload.filename or "").name or "document"
        extension = normalize_extension(filename)
        data = await upload.read(MAX_DOCUMENT_BYTES + 1)
        if not data:
            raise FileCorruptedError(f"Файл «{filename}» пустой")
        if len(data) > MAX_DOCUMENT_BYTES:
            raise FileTooLargeError(f"Файл «{filename}» больше 20 МБ")
        validate_signature(extension, data)
        content_type = upload.content_type or DEFAULT_CONTENT_TYPES.get(
            extension, "application/octet-stream"
        )
        return filename, extension, content_type, data
