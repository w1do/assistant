"""Ключи доступа к публичному API ассистента."""

import uuid
from datetime import datetime

from sqlalchemy import JSON, Boolean, ForeignKey, Index, String, Uuid, text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.modules.public_api.scopes import DEFAULT_API_KEY_SCOPES
from app.shared.models import TimestampMixin, UTCDateTime


class ApiKey(TimestampMixin, Base):
    """Ключ ассистента: в базе только хеш, полное значение показывается один раз."""

    __tablename__ = "api_keys"
    __table_args__ = (
        # У ассистента не больше одного активного ключа: гарантия на уровне базы.
        Index(
            "uq_api_keys_active_per_assistant",
            "assistant_id",
            unique=True,
            postgresql_where=text("is_active"),
            sqlite_where=text("is_active"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    assistant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("assistants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    key_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    prefix: Mapped[str] = mapped_column(String(16), nullable=False)
    last4: Mapped[str] = mapped_column(String(8), nullable=False)
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default="true"
    )
    scopes: Mapped[list[str]] = mapped_column(
        JSON,
        nullable=False,
        default=lambda: list(DEFAULT_API_KEY_SCOPES),
        server_default='["query", "tasks", "task_status", "modules"]',
    )
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    last_used_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
