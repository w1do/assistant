"""Модель Telegram-ассистента."""

import secrets
import uuid

from sqlalchemy import JSON, BigInteger, Boolean, Enum, ForeignKey, Integer, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.shared.enums import AssistantLanguage, AssistantTone, WebhookStatus, enum_values
from app.shared.models import TimestampMixin


def _default_webhook_secret() -> str:
    return secrets.token_urlsafe(32)


class Assistant(TimestampMixin, Base):
    __tablename__ = "assistants"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    avatar_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    bot_token_encrypted: Mapped[str | None] = mapped_column(Text, nullable=True)
    bot_username: Mapped[str | None] = mapped_column(String(64), nullable=True)
    telegram_bot_id: Mapped[int | None] = mapped_column(
        BigInteger, unique=True, index=True, nullable=True
    )
    admin_ids: Mapped[list[int]] = mapped_column(JSON, nullable=False, default=list)
    system_prompt: Mapped[str] = mapped_column(Text, nullable=False, default="")
    tone: Mapped[AssistantTone] = mapped_column(
        Enum(
            AssistantTone,
            name="assistant_tone",
            native_enum=False,
            length=20,
            values_callable=enum_values,
        ),
        nullable=False,
        default=AssistantTone.NEUTRAL,
    )
    language: Mapped[AssistantLanguage] = mapped_column(
        Enum(
            AssistantLanguage,
            name="assistant_language",
            native_enum=False,
            length=10,
            values_callable=enum_values,
        ),
        nullable=False,
        default=AssistantLanguage.AUTO,
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    webhook_secret: Mapped[str] = mapped_column(
        String(64), nullable=False, default=_default_webhook_secret, server_default=""
    )
    webhook_status: Mapped[WebhookStatus] = mapped_column(
        Enum(
            WebhookStatus,
            name="webhook_status",
            native_enum=False,
            length=10,
            values_callable=enum_values,
        ),
        nullable=False,
        default=WebhookStatus.NONE,
    )
    webhook_error: Mapped[str | None] = mapped_column(String(500), nullable=True)
    reactivation_enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    reactivation_days: Mapped[int] = mapped_column(
        Integer, nullable=False, default=14, server_default="14"
    )
    reactivation_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Ассистент доступен через публичный API по ключу.
    api_enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default="true"
    )
    # Страховка ассистента: в строгом режиме запрещены код, безопасность, инъекции
    # и уход от темы. Выключение возвращает прежнее свободное поведение.
    strict_mode: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default="true"
    )
    # Тема ассистента; пусто — держимся темы проекта.
    topic_scope: Mapped[str | None] = mapped_column(String(500), nullable=True)
    # Свои запретные темы; пустой список означает дефолтный набор (chat/guard_in.py).
    blocked_topics: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    # Внешняя база знаний (rag-search): настройки живут на ассистенте.
    external_kb_enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    external_kb_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    external_kb_project_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    external_kb_api_key_encrypted: Mapped[str | None] = mapped_column(Text, nullable=True)
