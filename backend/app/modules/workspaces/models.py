"""Модели Workspace, участия и приглашений."""

import uuid
from datetime import datetime

from sqlalchemy import Enum, ForeignKey, Integer, String, Text, UniqueConstraint, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.shared.enums import Role, role_values
from app.shared.models import TimestampMixin, UTCDateTime
from app.shared.time import utcnow

workspace_role_type = Enum(
    Role,
    name="workspace_role",
    native_enum=False,
    length=20,
    values_callable=role_values,
)


class Workspace(TimestampMixin, Base):
    __tablename__ = "workspaces"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    slug: Mapped[str] = mapped_column(String(120), unique=True, index=True, nullable=False)
    owner_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    llm_api_key_encrypted: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Настройки LLM уровня Workspace: свой эндпоинт чата и эмбеддингов.
    llm_chat_base_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    llm_chat_model: Mapped[str | None] = mapped_column(String(200), nullable=True)
    llm_chat_api_key_encrypted: Mapped[str | None] = mapped_column(Text, nullable=True)
    llm_embedding_provider: Mapped[str | None] = mapped_column(String(20), nullable=True)
    llm_embedding_base_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    llm_embedding_model: Mapped[str | None] = mapped_column(String(200), nullable=True)
    llm_embedding_api_key_encrypted: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Чем реально построен индекс Qdrant: пишется при успешной индексации документа.
    embedding_index_signature: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    embedding_index_model: Mapped[str | None] = mapped_column(String(200), nullable=True)
    embedding_index_dim: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # Единый баланс аккаунта в копейках, общий для всех ассистентов и каналов.
    balance_minor: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    discount_promo_code_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("promo_codes.id", ondelete="SET NULL"), nullable=True
    )
    discount_until: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)


class Membership(Base):
    __tablename__ = "memberships"
    __table_args__ = (UniqueConstraint("workspace_id", "user_id", name="uq_memberships_ws_user"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    role: Mapped[Role] = mapped_column(workspace_role_type, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), default=utcnow, server_default=func.now(), nullable=False
    )


class Invite(Base):
    __tablename__ = "invites"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True
    )
    email: Mapped[str] = mapped_column(String(320), nullable=False, index=True)
    role: Mapped[Role] = mapped_column(workspace_role_type, nullable=False)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    invited_by_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    accepted_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), default=utcnow, server_default=func.now(), nullable=False
    )
