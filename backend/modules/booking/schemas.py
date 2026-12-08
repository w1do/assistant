"""Схемы API модуля «Записи»: настройки расписания, слоты и заявки.

Имена и поля повторяют зафиксированный контракт панели и публичного API:
JSON в snake_case, даты — ISO-8601 с offset UTC, статусы — строки-значения enum.
"""

from datetime import datetime, time
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import Field, field_validator, model_validator

from app.shared.enums import Channel
from app.shared.schemas import APIModel

from .models import (
    DEFAULT_AUTO_RELEASE_ENABLED,
    DEFAULT_CLIENT_REMINDER_ENABLED,
    DEFAULT_CLIENT_REMINDER_HOURS,
    DEFAULT_HORIZON_DAYS,
    DEFAULT_PENDING_REMINDER_MINUTES,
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
    pending_reminder_minutes: int = Field(default=DEFAULT_PENDING_REMINDER_MINUTES, ge=1, le=43200)
    client_reminder_enabled: bool = DEFAULT_CLIENT_REMINDER_ENABLED
    client_reminder_hours: int = Field(default=DEFAULT_CLIENT_REMINDER_HOURS, ge=1, le=8760)
    auto_release_enabled: bool = DEFAULT_AUTO_RELEASE_ENABLED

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


class SlotCreate(APIModel):
    """Ручной слот вне сетки: окончание по умолчанию — плюс шаг слота."""

    starts_at: datetime
    ends_at: datetime | None = None

    @field_validator("starts_at", "ends_at")
    @classmethod
    def _check_aware(cls, value: datetime | None) -> datetime | None:
        return ensure_aware(value) if value is not None else None


class DecisionPayload(APIModel):
    """Решение администратора: необязательная причина отказа или отмены."""

    reason: str | None = Field(default=None, max_length=1000)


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


class AppointmentView(AppointmentBrief):
    """Заявка панели и публичного API: слот, перенос и комментарий клиента."""

    slot: SlotRef
    pending_slot: SlotRef | None = None
    comment: str | None = None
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


class PublicAppointment(AppointmentView):
    """Заявка публичного API: журнал событий заменяет клиенту push-уведомление."""

    events: list[AppointmentEventView] = Field(default_factory=list)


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
    """Запрос переноса: клиент подтверждает себя той же парой канал + внешний ID."""

    channel: Channel
    external_user_id: str = Field(min_length=1, max_length=255)
    slot_id: UUID


class AppointmentCancel(APIModel):
    channel: Channel
    external_user_id: str = Field(min_length=1, max_length=255)
