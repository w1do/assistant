"""Схемы API модуля «Записи»: настройки расписания, слоты и заявки.

Имена и поля повторяют зафиксированный контракт панели и публичного API:
JSON в snake_case, даты — ISO-8601 с offset UTC, статусы — строки-значения enum.
"""

from datetime import datetime, time
from typing import Literal
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import Field, ValidationInfo, field_validator, model_validator

from app.shared.enums import Channel
from app.shared.schemas import APIModel

from .models import (
    DEFAULT_AUTO_RELEASE_ENABLED,
    DEFAULT_CLIENT_REMINDER_ENABLED,
    DEFAULT_CLIENT_REMINDER_HOURS,
    DEFAULT_HORIZON_DAYS,
    DEFAULT_PAYMENT_HOLD_MINUTES,
    DEFAULT_RECEIPT_MAX_ATTEMPTS,
    DEFAULT_SLOT_DURATION_MINUTES,
    DEFAULT_TIMEZONE,
    DEFAULT_WORK_DAYS,
    DEFAULT_WORK_END,
    DEFAULT_WORK_START,
    AppointmentStatus,
    EventActor,
    EventKind,
    SlotSource,
    SlotStatus,
)

# Предел выборки календаря: защита от запроса «вся история за десять лет».
MAX_RANGE_DAYS = 62
MIN_SLOT_DURATION_MINUTES = 5
MAX_SLOT_DURATION_MINUTES = 480
MAX_HORIZON_DAYS = 365
MAX_PAYMENT_DETAILS = 1000
MAX_PAYMENT_RECIPIENT = 200
MIN_PAYMENT_HOLD_MINUTES = 10
MAX_PAYMENT_HOLD_MINUTES = 180
MIN_RECEIPT_ATTEMPTS = 1
MAX_RECEIPT_ATTEMPTS = 10
# Предел файла чека: больше 10 МБ Telegram и панель не принимают.
MAX_RECEIPT_BYTES = 10 * 1024 * 1024
RECEIPT_IMAGE_TYPES = ("image/jpeg", "image/png", "image/webp")
RECEIPT_PDF_TYPE = "application/pdf"


def parse_clock(value: str) -> time:
    """Разбирает «HH:MM» в `time`; иначе `ValueError` с текстом для 422."""
    try:
        parsed = time.fromisoformat(value)
    except ValueError:
        raise ValueError("Время должно быть в формате ЧЧ:ММ") from None
    if parsed.second or parsed.microsecond:
        raise ValueError("Время должно быть в формате ЧЧ:ММ")
    return parsed


def format_clock(value: time) -> str:
    return value.strftime("%H:%M")


def ensure_aware(value: datetime) -> datetime:
    """Время слота обязано прийти со смещением: наивное время неоднозначно."""
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("Время должно быть в ISO-8601 со смещением (например +03:00)")
    return value


class Break(APIModel):
    """Перерыв в расписании: слоты, пересекающиеся с ним, сетка не создаёт."""

    start: str
    end: str

    @field_validator("start", "end")
    @classmethod
    def _check_clock(cls, value: str) -> str:
        return format_clock(parse_clock(value.strip()))

    @model_validator(mode="after")
    def _check_order(self) -> "Break":
        if parse_clock(self.start) >= parse_clock(self.end):
            raise ValueError("Начало перерыва должно быть раньше окончания")
        return self


class Settings(APIModel):
    """Настройки расписания ассистента; тело PUT повторяет этот же объект."""

    timezone: str = DEFAULT_TIMEZONE
    slot_duration_minutes: int = Field(
        default=DEFAULT_SLOT_DURATION_MINUTES,
        ge=MIN_SLOT_DURATION_MINUTES,
        le=MAX_SLOT_DURATION_MINUTES,
    )
    work_days: list[int] = Field(default_factory=lambda: list(DEFAULT_WORK_DAYS))
    work_start: str = DEFAULT_WORK_START
    work_end: str = DEFAULT_WORK_END
    breaks: list[Break] = Field(default_factory=list)
    horizon_days: int = Field(default=DEFAULT_HORIZON_DAYS, ge=1, le=MAX_HORIZON_DAYS)
    # Предоплата: клиент платит по реквизитам и присылает чек в бот или в API.
    prepayment_enabled: bool = False
    prepayment_amount: int = Field(default=0, ge=0)
    payment_details: str = Field(default="", max_length=MAX_PAYMENT_DETAILS)
    payment_recipient: str = Field(default="", max_length=MAX_PAYMENT_RECIPIENT)
    payment_hold_minutes: int = Field(
        default=DEFAULT_PAYMENT_HOLD_MINUTES,
        ge=MIN_PAYMENT_HOLD_MINUTES,
        le=MAX_PAYMENT_HOLD_MINUTES,
    )
    receipt_max_attempts: int = Field(
        default=DEFAULT_RECEIPT_MAX_ATTEMPTS,
        ge=MIN_RECEIPT_ATTEMPTS,
        le=MAX_RECEIPT_ATTEMPTS,
    )
    client_reminder_enabled: bool = DEFAULT_CLIENT_REMINDER_ENABLED
    client_reminder_hours: int = Field(default=DEFAULT_CLIENT_REMINDER_HOURS, ge=1, le=8760)
    auto_release_enabled: bool = DEFAULT_AUTO_RELEASE_ENABLED

    @field_validator("payment_details", "payment_recipient")
    @classmethod
    def _strip_payment(cls, value: str) -> str:
        return value.strip()

    @field_validator("timezone")
    @classmethod
    def _check_timezone(cls, value: str) -> str:
        name = value.strip()
        try:
            ZoneInfo(name)
        except (ZoneInfoNotFoundError, ValueError):
            raise ValueError(f"Неизвестная таймзона «{name}»") from None
        return name

    @field_validator("work_days")
    @classmethod
    def _check_work_days(cls, value: list[int]) -> list[int]:
        for day in value:
            if day < 0 or day > 6:
                raise ValueError("День недели — число от 0 (понедельник) до 6 (воскресенье)")
        return sorted(set(value))

    @field_validator("work_start", "work_end")
    @classmethod
    def _check_clock(cls, value: str) -> str:
        return format_clock(parse_clock(value.strip()))

    @model_validator(mode="after")
    def _check_work_hours(self) -> "Settings":
        if parse_clock(self.work_start) >= parse_clock(self.work_end):
            raise ValueError("Начало рабочего дня должно быть раньше окончания")
        return self

    @model_validator(mode="after")
    def _check_prepayment(self, info: ValidationInfo) -> "Settings":
        if not self.prepayment_enabled:
            return self
        if self.prepayment_amount <= 0:
            raise ValueError("Сумма предоплаты должна быть больше нуля, если она включена")
        if not self.payment_recipient:
            raise ValueError("Укажите получателя платежа — он сверяется с чеком")
        # Настройки, сохранённые раньше, могли остаться без реквизитов: читать их надо
        # (иначе падал бы GET /settings), а сохранять через API без реквизитов нельзя.
        if not self.payment_details and not (info.context or {}).get("saved"):
            raise ValueError(
                "Укажите реквизиты для перевода: без них клиент не сможет оплатить предоплату"
            )
        return self


class SlotCreate(APIModel):
    """Ручной слот вне сетки: окончание по умолчанию — плюс шаг слота."""

    starts_at: datetime
    ends_at: datetime | None = None

    @field_validator("starts_at", "ends_at")
    @classmethod
    def _check_aware(cls, value: datetime | None) -> datetime | None:
        return ensure_aware(value) if value is not None else None


class AppointmentBrief(APIModel):
    """Клиент и статус заявки: то, что видно в ячейке календаря."""

    id: UUID
    status: AppointmentStatus
    client_name: str
    client_contact: str | None = None
    client_channel: Channel


class SlotRef(APIModel):
    """Ссылка на слот в заявке: время в UTC с offset."""

    id: UUID
    starts_at: datetime
    ends_at: datetime


class SlotView(APIModel):
    """Слот календаря панели вместе с занимающей его заявкой."""

    id: UUID
    starts_at: datetime
    ends_at: datetime
    status: SlotStatus
    source: SlotSource
    appointment: AppointmentBrief | None = None


class SlotRange(APIModel):
    """Слоты за период в таймзоне ассистента."""

    timezone: str
    items: list[SlotView]


class PublicSlot(APIModel):
    """Свободный слот публичного API: только время, без данных заявки."""

    id: UUID
    starts_at: datetime
    ends_at: datetime


class PublicSlotRange(APIModel):
    timezone: str
    items: list[PublicSlot]


class ReceiptCheck(APIModel):
    """Итог разбора чека: вердикт, причина и распознанные поля."""

    verdict: Literal["accepted", "rejected"]
    reason: str | None = None
    amount: float | None = None
    recipient: str | None = None
    paid_at: str | None = None
    checked_at: datetime


class AppointmentView(AppointmentBrief):
    """Заявка панели и публичного API: слот, предоплата и комментарий клиента."""

    slot: SlotRef
    comment: str | None = None
    amount: int | None = None
    payment_deadline: datetime | None = None
    paid_at: datetime | None = None
    receipt_attempts: int = 0
    # Чек не проверен автоматически и ждёт ручного разбора: исключение, не статус.
    receipt_review: bool = False
    receipt_check: ReceiptCheck | None = None
    created_at: datetime
    updated_at: datetime


class AppointmentEventView(APIModel):
    """Событие журнала заявки."""

    id: UUID
    kind: EventKind
    actor: EventActor
    actor_user_id: UUID | None = None
    payload: dict = Field(default_factory=dict)
    created_at: datetime


class AppointmentDetail(AppointmentView):
    events: list[AppointmentEventView] = Field(default_factory=list)


class PaymentInfo(APIModel):
    """Реквизиты предоплаты для клиента: сумма в рублях и срок оплаты."""

    amount: int
    details: str
    recipient: str
    deadline: datetime


class PublicAppointment(AppointmentView):
    """Заявка публичного API: журнал событий заменяет клиенту push-уведомление."""

    events: list[AppointmentEventView] = Field(default_factory=list)
    # Куда и сколько платить: только у заявки, которая ждёт оплату.
    payment: PaymentInfo | None = None


class AppointmentList(APIModel):
    items: list[AppointmentView]


class PublicAppointmentList(APIModel):
    items: list[PublicAppointment]


class AppointmentCreate(APIModel):
    """Заявка из публичного API: клиент идентифицируется каналом и внешним ID."""

    slot_id: UUID
    channel: Channel
    external_user_id: str = Field(min_length=1, max_length=255)
    client_name: str = Field(min_length=1, max_length=255)
    client_contact: str = Field(min_length=1, max_length=255)
    comment: str | None = Field(default=None, max_length=2000)

    @field_validator("client_name", "client_contact", "external_user_id")
    @classmethod
    def _strip(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Значение не может быть пустым")
        return stripped


class AppointmentReschedule(APIModel):
    """Запрос переноса: клиент называет себя той же парой канал + внешний ID."""

    channel: Channel
    external_user_id: str = Field(min_length=1, max_length=255)
    slot_id: UUID


class AppointmentCancel(APIModel):
    channel: Channel
    external_user_id: str = Field(min_length=1, max_length=255)


class ReceiptReviewAccept(APIModel):
    """Ручное принятие чека: причина обязательна, её видно в журнале записи."""

    reason: str = Field(min_length=1, max_length=500)

    @field_validator("reason")
    @classmethod
    def _strip(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Причина не может быть пустой")
        return stripped


class ReceiptResult(APIModel):
    """Ответ на присланный чек: вердикт, причина и заявка после проверки."""

    verdict: Literal["accepted", "rejected"]
    reason: str | None = None
    appointment: PublicAppointment
