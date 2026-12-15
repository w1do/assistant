"""Диалоги с пользователями по каналам, сообщения и журнал запросов."""

import uuid
from datetime import datetime

from sqlalchemy import (
    JSON,
    Boolean,
    Enum,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.shared.enums import Channel, MessageRole, RequestStatus, enum_values
from app.shared.models import TimestampMixin, UTCDateTime, channel_type
from app.shared.time import utcnow

request_status_type = Enum(
    RequestStatus,
    name="request_status",
    native_enum=False,
    length=20,
    values_callable=enum_values,
)


class Conversation(Base):
    """Диалог: ассистент + канал + внешний идентификатор пользователя."""

    __tablename__ = "conversations"
    __table_args__ = (
        UniqueConstraint(
            "assistant_id", "channel", "external_user_id", name="uq_conversations_dialog"
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    assistant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("assistants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    # Пользователь бота Telegram; у остальных каналов связи с bot_users нет.
    bot_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid,
        ForeignKey("bot_users.id", ondelete="CASCADE"),
        nullable=True,
        unique=True,
        index=True,
    )
    channel: Mapped[Channel] = mapped_column(
        channel_type, nullable=False, default=Channel.TELEGRAM, server_default="telegram"
    )
    external_user_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, nullable=False)


class Message(Base):
    __tablename__ = "messages"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    conversation_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    role: Mapped[MessageRole] = mapped_column(
        Enum(
            MessageRole,
            name="message_role",
            native_enum=False,
            length=20,
            values_callable=enum_values,
        ),
        nullable=False,
    )
    content: Mapped[str] = mapped_column(Text, nullable=False)
    sources: Mapped[list[dict]] = mapped_column(JSON, nullable=False, default=list)
    # Результаты инструментов хода: модели нужны на следующем сообщении, клиенту — нет.
    tool_context: Mapped[list[dict] | None] = mapped_column(JSON, nullable=True)
    is_fallback: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    is_escalation: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    channel: Mapped[Channel] = mapped_column(
        channel_type, nullable=False, default=Channel.TELEGRAM, server_default="telegram"
    )
    external_user_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, nullable=False)


class RequestLog(TimestampMixin, Base):
    """Запрос к ассистенту и ответ на него; для асинхронного режима — задача по task_id."""

    __tablename__ = "request_logs"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True
    )
    assistant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("assistants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    api_key_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("api_keys.id", ondelete="SET NULL"), nullable=True
    )
    channel: Mapped[Channel] = mapped_column(channel_type, nullable=False)
    external_user_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    question: Mapped[str] = mapped_column(Text, nullable=False)
    answer: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Полный ответ API (текст, кнопки, ссылки, действия) для опроса задачи и панели.
    response_payload: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    status: Mapped[RequestStatus] = mapped_column(
        request_status_type, nullable=False, default=RequestStatus.PENDING
    )
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    error_message: Mapped[str | None] = mapped_column(String(500), nullable=True)
    scenario_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("scenario.id", ondelete="SET NULL"), nullable=True
    )
    node_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    is_fallback: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    base_price_minor: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    price_minor: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    charged_minor: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )


class GuardEvent(Base):
    """Срабатывание страховки ассистента: вход (`in`) или ответ модели (`out`)."""

    __tablename__ = "guard_events"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    assistant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("assistants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    # `in` — сообщение пользователя не пущено в LLM, `out` — ответ модели отклонён.
    kind: Mapped[str] = mapped_column(String(8), nullable=False)
    reason: Mapped[str] = mapped_column(String(64), nullable=False)
    # Короткий фрагмент сообщения или ответа для разбора в панели.
    snippet: Mapped[str] = mapped_column(String(500), nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), default=utcnow, server_default=func.now(), nullable=False
    )
