"""Схемы документа базы знаний."""

from datetime import datetime
from uuid import UUID

from app.shared.enums import DocumentStatus
from app.shared.schemas import APIModel


class DocumentRead(APIModel):
    id: UUID
    assistant_id: UUID
    workspace_id: UUID
    filename: str
    content_type: str
    ext: str
    size_bytes: int
    status: DocumentStatus
    error_message: str | None = None
    chunks_count: int
    progress: int
    created_at: datetime
