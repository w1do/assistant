"""Таблицы модуля «Записи»: настройки расписания, слоты, заявки и журнал событий.

Все времена хранятся в UTC (`UTCDateTime` ядра), а показываются в таймзоне
ассистента из `booking_settings.timezone`. Таблицы модуля живут в общей схеме
ядра с префиксом `booking_`, потому что отдельных Postgres-схем у модулей нет.
"""

import uuid
from datetime import datetime
from enum import StrEnum

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    Enum,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.shared.enums import Channel, enum_values
from app.shared.models import UTCDateTime, channel_type
from app.shared.time import utcnow

# Значения по умолчанию: расписание «пн–пт 09:00–18:00» и таймзона Москвы.
DEFAULT_TIMEZONE = "Europe/Moscow"
DEFAULT_SLOT_DURATION_MINUTES = 60
DEFAULT_WORK_DAYS = (0, 1, 2, 3, 4)
DEFAULT_WORK_START = "09:00"
DEFAULT_WORK_END = "18:00"
DEFAULT_HORIZON_DAYS = 14
DEFAULT_PAYMENT_HOLD_MINUTES = 30
DEFAULT_RECEIPT_MAX_ATTEMPTS = 3
DEFAULT_CLIENT_REMINDER_ENABLED = True
DEFAULT_CLIENT_REMINDER_HOURS = 24
DEFAULT_AUTO_RELEASE_ENABLED = True


class SlotStatus(StrEnum):
    """Статус слота: свободен, ждёт оплату, занят или закрыт админом."""

    FREE = "free"
    HELD = "held"
    BUSY = "busy"
    CLOSED = "closed"


class SlotSource(StrEnum):
    """Откуда слот: из сетки расписания или добавлен админом вручную."""

    GRID = "grid"
    MANUAL = "manual"


class AppointmentStatus(StrEnum):
    """Статус заявки: ждёт оплату, записана, услуга оказана, снята или истекла."""

    AWAITING_PAYMENT = "awaiting_payment"
    BOOKED = "booked"
    COMPLETED = "completed"
    CANCELLED = "cancelled"
    EXPIRED = "expired"


class EventKind(StrEnum):
    """Событие жизненного цикла заявки: журнал виден в панели и через API."""

    CREATED = "created"
    RECEIPT_RECEIVED = "receipt_received"
    RECEIPT_REJECTED = "receipt_rejected"
    RECEIPT_NEEDS_REVIEW = "receipt_needs_review"
    RECEIPT_ACCEPTED_MANUALLY = "receipt_accepted_manually"
    PAID = "paid"
    RESCHEDULED = "rescheduled"
    CANCELLED = "cancelled"
    EXPIRED = "expired"
    RELEASED = "released"
    REMINDER_CLIENT = "reminder_client"
    COMPLETED = "completed"


class DialogStep(StrEnum):
    """Шаг диалога записи в боте: имя → телефон → пожелание."""

    NAME = "name"
    PHONE = "phone"
    COMMENT = "comment"


class EventActor(StrEnum):
    """Кто инициировал событие: админ панели, клиент или планировщик."""

    ADMIN = "admin"
    CLIENT = "client"
    SYSTEM = "system"


# Заявки, которые держат слот: ждущая оплаты и записанная.
ACTIVE_STATUSES = (
    AppointmentStatus.AWAITING_PAYMENT,
    AppointmentStatus.BOOKED,
)


class BookingSettings(Base):
    """Расписание ассистента: одна строка на ассистента."""

    __tablename__ = "booking_settings"
    __table_args__ = (UniqueConstraint("assistant_id", name="uq_booking_settings_assistant_id"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    assistant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("assistants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    timezone: Mapped[str] = mapped_column(
        String(64), nullable=False, default=DEFAULT_TIMEZONE, server_default=DEFAULT_TIMEZONE
    )
    slot_duration_minutes: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=DEFAULT_SLOT_DURATION_MINUTES,
        server_default=str(DEFAULT_SLOT_DURATION_MINUTES),
    )
    work_days: Mapped[list[int]] = mapped_column(
        JSON, nullable=False, default=lambda: list(DEFAULT_WORK_DAYS)
    )
    work_start: Mapped[str] = mapped_column(
        String(5), nullable=False, default=DEFAULT_WORK_START, server_default=DEFAULT_WORK_START
    )
    work_end: Mapped[str] = mapped_column(
        String(5), nullable=False, default=DEFAULT_WORK_END, server_default=DEFAULT_WORK_END
    )
    # Перерывы в таймзоне ассистента: [{"start": "13:00", "end": "14:00"}].
    breaks: Mapped[list[dict]] = mapped_column(JSON, nullable=False, default=list)
    horizon_days: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=DEFAULT_HORIZON_DAYS,
        server_default=str(DEFAULT_HORIZON_DAYS),
    )
    # Предоплата: клиент платит по реквизитам и присылает чек, запись создаётся сама.
    prepayment_enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    prepayment_amount: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    payment_details: Mapped[str] = mapped_column(
        Text, nullable=False, default="", server_default=""
    )
    payment_recipient: Mapped[str] = mapped_column(
        String(200), nullable=False, default="", server_default=""
    )
    payment_hold_minutes: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=DEFAULT_PAYMENT_HOLD_MINUTES,
        server_default=str(DEFAULT_PAYMENT_HOLD_MINUTES),
    )
    receipt_max_attempts: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=DEFAULT_RECEIPT_MAX_ATTEMPTS,
        server_default=str(DEFAULT_RECEIPT_MAX_ATTEMPTS),
    )
    client_reminder_enabled: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=DEFAULT_CLIENT_REMINDER_ENABLED,
        server_default="true",
    )
    client_reminder_hours: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=DEFAULT_CLIENT_REMINDER_HOURS,
        server_default=str(DEFAULT_CLIENT_REMINDER_HOURS),
    )
    # Автоосвобождение: слот освобождается по окончании времени, заявка — completed.
    auto_release_enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default="true"
    )
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), default=utcnow, onupdate=utcnow, nullable=False
    )


class BookingDialog(Base):
    """Незаконченный диалог записи в канале: шаг и выбранный слот.

    Слот не резервируется, пока клиент вводит имя и телефон: он остаётся
    свободным и его может занять кто-то другой.
    """

    __tablename__ = "booking_dialogs"
    __table_args__ = (
        UniqueConstraint(
            "assistant_id", "channel", "external_user_id", name="uq_booking_dialogs_dialog"
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    assistant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("assistants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    channel: Mapped[Channel] = mapped_column(channel_type, nullable=False)
    external_user_id: Mapped[str] = mapped_column(String(255), nullable=False)
    chat_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    slot_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("booking_slots.id", ondelete="CASCADE"), nullable=False
    )
    step: Mapped[DialogStep] = mapped_column(
        Enum(
            DialogStep,
            name="booking_dialog_step",
            native_enum=False,
            length=16,
            values_callable=enum_values,
        ),
        nullable=False,
        default=DialogStep.NAME,
        server_default=DialogStep.NAME.value,
    )
    # Спрашивать ли пожелание после телефона: поле ноды `ask_contact`.
    ask_comment: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default="true"
    )
    client_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    client_contact: Mapped[str | None] = mapped_column(String(255), nullable=True)
    comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), default=utcnow, onupdate=utcnow, nullable=False
    )


class BookingSlot(Base):
    """Слот календаря: единица резервирования под запись клиента."""

    __tablename__ = "booking_slots"
    __table_args__ = (
        UniqueConstraint("assistant_id", "starts_at", name="uq_booking_slots_assistant_start"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    assistant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("assistants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    starts_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, index=True)
    ends_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    status: Mapped[SlotStatus] = mapped_column(
        Enum(
            SlotStatus,
            name="booking_slot_status",
            native_enum=False,
            length=16,
            values_callable=enum_values,
        ),
        nullable=False,
        default=SlotStatus.FREE,
        server_default=SlotStatus.FREE.value,
    )
    source: Mapped[SlotSource] = mapped_column(
        Enum(
            SlotSource,
            name="booking_slot_source",
            native_enum=False,
            length=16,
            values_callable=enum_values,
        ),
        nullable=False,
        default=SlotSource.GRID,
        server_default=SlotSource.GRID.value,
    )
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), default=utcnow, onupdate=utcnow, nullable=False
    )


class BookingAppointment(Base):
    """Заявка на запись: клиент, канал, комментарий и статусы жизненного цикла."""

    __tablename__ = "booking_appointments"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    assistant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("assistants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    slot_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("booking_slots.id", ondelete="CASCADE"), nullable=False, index=True
    )
    status: Mapped[AppointmentStatus] = mapped_column(
        Enum(
            AppointmentStatus,
            name="booking_appointment_status",
            native_enum=False,
            length=20,
            values_callable=enum_values,
        ),
        nullable=False,
        default=AppointmentStatus.BOOKED,
        server_default=AppointmentStatus.BOOKED.value,
        index=True,
    )
    client_channel: Mapped[Channel] = mapped_column(channel_type, nullable=False)
    client_external_id: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    client_name: Mapped[str] = mapped_column(String(255), nullable=False)
    client_contact: Mapped[str | None] = mapped_column(String(255), nullable=True)
    comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Предоплата: снимок суммы, срок оплаты, факт оплаты и разбор чека.
    amount: Mapped[int | None] = mapped_column(Integer, nullable=True)
    payment_deadline: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    paid_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    receipt_attempts: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    # Сбои проверки без траты попытки: два подряд уходят на ручной разбор.
    receipt_failures: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    # Чек не проверен автоматически и ждёт ручного разбора — исключение, не статус.
    receipt_review: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    # `file_unique_id` чека: по нему отсекается повтор одного файла в другой заявке.
    receipt_file_unique_id: Mapped[str | None] = mapped_column(
        String(255), nullable=True, index=True
    )
    receipt_check: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    client_reminded_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), default=utcnow, onupdate=utcnow, nullable=False
    )


class BookingAppointmentEvent(Base):
    """Журнал заявки: кто и что сделал, в том числе уведомления планировщика."""

    __tablename__ = "booking_appointment_events"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    appointment_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("booking_appointments.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    kind: Mapped[EventKind] = mapped_column(
        Enum(
            EventKind,
            name="booking_event_kind",
            native_enum=False,
            length=32,
            values_callable=enum_values,
        ),
        nullable=False,
    )
    actor: Mapped[EventActor] = mapped_column(
        Enum(
            EventActor,
            name="booking_event_actor",
            native_enum=False,
            length=16,
            values_callable=enum_values,
        ),
        nullable=False,
    )
    # Админ панели; действие из Telegram администратором бота пользователя не имеет.
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    payload: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, nullable=False)
