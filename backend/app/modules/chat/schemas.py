"""Схемы диалогов и тест-чата."""

from datetime import datetime
from uuid import UUID

from pydantic import Field

from app.shared.enums import (
    Channel,
    LeadDeliveryStatus,
    MessageRole,
    RequestStatus,
    WebhookStatus,
)
from app.shared.schemas import APIModel


class TestChatMessage(APIModel):
    role: MessageRole
    content: str = Field(min_length=1, max_length=8000)


class TestChatRequest(APIModel):
    message: str = Field(min_length=1, max_length=8000)
    history: list[TestChatMessage] = Field(default_factory=list)


class ChatSourceRead(APIModel):
    filename: str
    page: int | None = None
    score: float
    origin: str = "local"


class TestChatResponse(APIModel):
    answer: str
    sources: list[ChatSourceRead] = Field(default_factory=list)
    fallback: bool = False
    escalated: bool = False
    # Заявка, созданная в тест-чате: админам она не отправляется, её видно в панели.
    lead_id: UUID | None = None
    lead_delivery_status: LeadDeliveryStatus | None = None


class TestTelegramFailure(APIModel):
    chat_id: int
    error: str


class TestTelegramResponse(APIModel):
    ok: bool
    delivered_to: list[int] = Field(default_factory=list)
    failed: list[TestTelegramFailure] = Field(default_factory=list)
    webhook_url: str | None = None
    pending_update_count: int = 0
    last_error_message: str | None = None
    webhook_status: WebhookStatus = WebhookStatus.NONE


class MessageRead(APIModel):
    id: UUID
    role: MessageRole
    content: str
    sources: list[dict] = Field(default_factory=list)
    is_fallback: bool
    is_escalation: bool
    created_at: datetime


class RequestLogRead(APIModel):
    """Запрос к ассистенту и ответ на него для раздела логов панели."""

    id: UUID
    channel: Channel
    external_user_id: str | None = None
    question: str
    answer: str | None = None
    status: RequestStatus
    error_code: str | None = None
    error_message: str | None = None
    duration_ms: int | None = None
    base_price_minor: int = 0
    price_minor: int = 0
    charged_minor: int = 0
    scenario_id: UUID | None = None
    node_id: str | None = None
    is_fallback: bool = False
    created_at: datetime


class GuardEventRead(APIModel):
    """Срабатывание страховки: `in` — сообщение пользователя, `out` — ответ модели."""

    id: UUID
    kind: str
    reason: str
    snippet: str
    created_at: datetime


def message_read(message) -> MessageRead:
    return MessageRead(
        id=message.id,
        role=message.role,
        content=message.content,
        sources=list(message.sources or []),
        is_fallback=message.is_fallback,
        is_escalation=message.is_escalation,
        created_at=message.created_at,
    )
