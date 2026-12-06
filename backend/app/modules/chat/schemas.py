"""Схемы диалогов и тест-чата."""

from datetime import datetime
from uuid import UUID

from pydantic import Field

from app.shared.enums import MessageRole, WebhookStatus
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


class TestChatResponse(APIModel):
    answer: str
    sources: list[ChatSourceRead] = Field(default_factory=list)
    fallback: bool = False
    escalated: bool = False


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
