"""Схемы журнала действий."""

from datetime import datetime
from typing import Any
from uuid import UUID

from app.shared.schemas import APIModel


class AuditLogRead(APIModel):
    """Запись журнала действий в ответе API."""

    id: UUID
    workspace_id: UUID | None = None
    actor_user_id: UUID | None = None
    actor_email: str | None = None
    action: str
    target_type: str
    target_id: str | None = None
    details: dict[str, Any] | None = None
    created_at: datetime
