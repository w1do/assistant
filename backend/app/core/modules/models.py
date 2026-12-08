"""Таблицы ядра модульной системы: установка на проект и включение у ассистента."""

import uuid
from datetime import datetime

from sqlalchemy import JSON, Boolean, Enum, ForeignKey, String, UniqueConstraint, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.shared.enums import ModuleSource, ModuleStatus, enum_values
from app.shared.models import UTCDateTime
from app.shared.time import utcnow


class InstalledModule(Base):
    """Модуль, установленный на проект: одна строка на пару workspace + ключ."""

    __tablename__ = "installed_modules"
    __table_args__ = (
        UniqueConstraint("workspace_id", "module_key", name="uq_installed_modules_workspace_key"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True
    )
    module_key: Mapped[str] = mapped_column(String(64), nullable=False)
    version: Mapped[str] = mapped_column(String(32), nullable=False, default="")
    source: Mapped[ModuleSource] = mapped_column(
        Enum(
            ModuleSource,
            name="module_source",
            native_enum=False,
            length=16,
            values_callable=enum_values,
        ),
        nullable=False,
        default=ModuleSource.LOCAL,
    )
    status: Mapped[ModuleStatus] = mapped_column(
        Enum(
            ModuleStatus,
            name="module_status",
            native_enum=False,
            length=16,
            values_callable=enum_values,
        ),
        nullable=False,
        default=ModuleStatus.INSTALLING,
    )
    error: Mapped[str | None] = mapped_column(String(500), nullable=True)
    installed_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), default=utcnow, server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime(),
        default=utcnow,
        onupdate=utcnow,
        server_default=func.now(),
        nullable=False,
    )


class AssistantModule(Base):
    """Включение модуля у ассистента и настройки модуля в его контексте."""

    __tablename__ = "assistant_modules"
    __table_args__ = (
        UniqueConstraint("assistant_id", "module_key", name="uq_assistant_modules_assistant_key"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    assistant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("assistants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    module_key: Mapped[str] = mapped_column(String(64), nullable=False)
    enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    settings: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime(),
        default=utcnow,
        onupdate=utcnow,
        server_default=func.now(),
        nullable=False,
    )
