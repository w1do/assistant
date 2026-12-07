"""Общие миксины и типы ORM-моделей."""

from datetime import datetime

from sqlalchemy import DateTime, Enum, func
from sqlalchemy.engine import Dialect
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import TypeDecorator

from app.shared.enums import Channel, enum_values
from app.shared.time import ensure_utc, utcnow

channel_type = Enum(
    Channel,
    name="dialog_channel",
    native_enum=False,
    length=20,
    values_callable=enum_values,
)


class UTCDateTime(TypeDecorator[datetime]):
    """Дата-время в UTC: SQLite хранит без таймзоны, поэтому приводим на границе ORM."""

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value: datetime | None, dialect: Dialect) -> datetime | None:
        return ensure_utc(value) if value is not None else None

    def process_result_value(self, value: datetime | None, dialect: Dialect) -> datetime | None:
        return ensure_utc(value) if value is not None else None


class TimestampMixin:
    """`created_at` / `updated_at` для всех таблиц."""

    created_at: Mapped[datetime] = mapped_column(
        UTCDateTime(),
        default=utcnow,
        server_default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime(),
        default=utcnow,
        onupdate=utcnow,
        server_default=func.now(),
        nullable=False,
    )
