"""Заявка клиента: обращение из свободного диалога или сценария."""

import uuid
from datetime import datetime

from sqlalchemy import (
    JSON,
    BigInteger,
    Enum,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.shared.enums import (
    Channel,
    LeadDeliveryStatus,
    LeadSource,
    LeadStatus,
    enum_values,
)
from app.shared.models import TimestampMixin, UTCDateTime, channel_type

lead_source_type = Enum(
    LeadSource,
    name="lead_source",
    native_enum=False,
    length=20,
    values_callable=enum_values,
)
lead_status_type = Enum(
    LeadStatus,
    name="lead_status",
    native_enum=False,
    length=20,
    values_callable=enum_values,
)
lead_delivery_status_type = Enum(
    LeadDeliveryStatus,
    name="lead_delivery_status",
    native_enum=False,
    length=20,
    values_callable=enum_values,
)


class Lead(TimestampMixin, Base):
    """Заявка: кто и что просит, итог доставки карточки администраторам и статус."""

    __tablename__ = "leads"
    __table_args__ = (Index("ix_leads_assistant_external", "assistant_id", "external_user_id"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True
    )
    assistant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("assistants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    # Пользователь бота и диалог живут дольше заявки не всегда: заявка остаётся в панели.
    bot_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("bot_users.id", ondelete="SET NULL"), nullable=True
    )
    conversation_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("conversations.id", ondelete="SET NULL"), nullable=True
    )
    channel: Mapped[Channel] = mapped_column(
        channel_type, nullable=False, default=Channel.TELEGRAM, server_default="telegram"
    )
    external_user_id: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    source: Mapped[LeadSource] = mapped_column(
        lead_source_type, nullable=False, default=LeadSource.CHAT, server_default="chat"
    )
    client_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # Телефон, email или @username — то, что клиент назвал сам.
    contact: Mapped[str | None] = mapped_column(String(255), nullable=True)
    service: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # Удобное время словами клиента: заявка не резервирует слот.
    preferred_time: Mapped[str | None] = mapped_column(String(255), nullable=True)
    comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Все прочие поля обращения: свободный диалог отдаёт их из аргументов инструмента,
    # сценарий — собранные поля диалога.
    details: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    status: Mapped[LeadStatus] = mapped_column(
        lead_status_type, nullable=False, default=LeadStatus.NEW, server_default="new"
    )
    delivery_status: Mapped[LeadDeliveryStatus] = mapped_column(
        lead_delivery_status_type,
        nullable=False,
        default=LeadDeliveryStatus.PENDING,
        server_default="pending",
    )
    delivered_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    # Список `{"chat_id": int | null, "error": str}`: кто из администраторов не получил карточку.
    delivery_errors: Mapped[list[dict]] = mapped_column(JSON, nullable=False, default=list)
    # Telegram id администратора, который работал с заявкой в боте (наследие кнопок).
    decided_by: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    delivered_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
