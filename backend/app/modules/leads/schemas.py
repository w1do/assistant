"""Схемы заявок панели и публичного ответа."""

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import Field

from app.shared.enums import Channel, LeadDeliveryStatus, LeadSource, LeadStatus
from app.shared.schemas import APIModel


class LeadRead(APIModel):
    """Заявка целиком: контакты клиента, решение и итог доставки карточки."""

    id: UUID
    workspace_id: UUID
    assistant_id: UUID
    bot_user_id: UUID | None = None
    conversation_id: UUID | None = None
    channel: Channel
    external_user_id: str
    source: LeadSource
    client_name: str | None = None
    contact: str | None = None
    service: str | None = None
    preferred_time: str | None = None
    comment: str | None = None
    details: dict[str, Any] = Field(default_factory=dict)
    status: LeadStatus
    delivery_status: LeadDeliveryStatus
    delivered_count: int = 0
    delivery_errors: list[dict[str, Any]] = Field(default_factory=list)
    decided_by: int | None = None
    created_at: datetime
    updated_at: datetime
    delivered_at: datetime | None = None


class LeadStatusUpdate(APIModel):
    status: LeadStatus
