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


class ExternalKnowledgeSettingsRead(APIModel):
    """Настройки внешней базы знаний ассистента; секрет отдаётся только маской."""

    enabled: bool
    url: str | None = None
    project_id: str | None = None
    api_key_masked: str | None = None


class ExternalKnowledgeSettingsUpdate(APIModel):
    enabled: bool
    url: str | None = None
    project_id: str | None = None
    # Пустой или отсутствующий ключ сохраняет прежний; clear_api_key его очищает.
    api_key: str | None = None
    clear_api_key: bool = False


class ExternalKnowledgeCheckRequest(APIModel):
    """Проверка подключения: переданные поля важнее сохранённых."""

    url: str | None = None
    project_id: str | None = None
    api_key: str | None = None


class ExternalKnowledgeCheckResult(APIModel):
    ok: bool
    status: str
    message: str


class KnowledgeReindexResult(APIModel):
    """Сколько документов Workspace поставлено в очередь переиндексации."""

    queued: int
