"""Доменная логика модуля «Записи»: настройки, сетка, слоты и заявки.

Занятие слота всегда идёт условным `UPDATE ... WHERE status = 'free'` с проверкой
`rowcount`: два клиента на один слот не проходят, второй получает 409
`slot_unavailable`. Настройки расписания и сетка живут в таймзоне ассистента, а в
базе все времена — UTC.
"""

import logging
import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.errors import ConflictError, NotFoundError, ValidationFailedError
from app.core.modules.models import AssistantModule, InstalledModule
from app.modules.assistants.models import Assistant
from app.modules.telegram.deps import TelegramClientFactory
from app.shared.enums import Channel, ModuleStatus
from app.shared.llm.base import ChatModel
from app.shared.time import ensure_utc, utcnow

from . import grid, notify, receipt
from .models import (
    ACTIVE_STATUSES,
    AppointmentStatus,
    BookingAppointment,
    BookingAppointmentEvent,
    BookingDialog,
    BookingSettings,
    BookingSlot,
    DialogStep,
    EventActor,
    EventKind,
    SlotSource,
    SlotStatus,
)
from .schemas import (
    AppointmentBrief,
    AppointmentEventView,
    AppointmentView,
    PaymentInfo,
    PublicAppointment,
    ReceiptCheck,
    Settings,
    SlotRef,
    SlotView,
)

logger = logging.getLogger(__name__)

MODULE_KEY = "booking"
# Телефон: 10–15 цифр, международный «+» и разделители не мешают.
PHONE_PATTERN = re.compile(r"^\+?\d{10,15}$")
PHONE_SEPARATORS = re.compile(r"[\s\-()]")
RECEIPT_FAILED_TEXT = "Не получилось проверить чек, пришлите его ещё раз через минуту"
RECEIPT_LIMIT_TEXT = (
    "Чек не прошёл проверку {attempts} раз, запись снята. Если вы уже оплатили — напишите нам."
)
RECEIPT_REVIEW_TEXT = (
    "Чек отправлен на проверку, запись пока не подтверждена. "
    "Слот держим за вами до {deadline} ({timezone})."
)
RECEIPT_REVIEW_SHORT_TEXT = "Чек отправлен на проверку, запись пока не подтверждена."
# Причина в разборе чека: автопроверка не вынесла решения, а не «чек плохой».
RECEIPT_REVIEW_REASON = "Чек не проверен автоматически — нужна ручная проверка."
PAYMENT_NOT_CONFIGURED_TEXT = "Оплата временно недоступна: реквизиты для перевода ещё не заполнены."
PAID_TEXT = "Оплата получена, вы записаны на {moment} ({timezone}). Ждём вас!"
# Сколько сбоев проверки подряд терпим, прежде чем отдать чек человеку.
RECEIPT_REVIEW_FAILURES = 2


def slot_unavailable(reason: str = "Слот уже занят, выберите другое время") -> ConflictError:
    return ConflictError(reason, code="slot_unavailable")


def slot_conflict(reason: str = "Слот пересекается с существующим") -> ConflictError:
    return ConflictError(reason, code="slot_conflict")


def slot_not_free(reason: str = "Слот занят или уже закрыт") -> ConflictError:
    return ConflictError(reason, code="slot_not_free")


def invalid_status(reason: str = "Действие недопустимо в текущем статусе заявки") -> ConflictError:
    return ConflictError(reason, code="invalid_status")


def appointment_not_found() -> NotFoundError:
    return NotFoundError("Заявка не найдена", code="appointment_not_found")


# --- настройки ---------------------------------------------------------------


def settings_from_row(row: BookingSettings | None) -> Settings:
    """Строка настроек → схема; без строки действуют значения по умолчанию."""
    if row is None:
        return Settings()
    # `saved`: строка уже в базе, и читать её надо даже с пустыми реквизитами —
    # сохранять такие настройки через API схема не даст.
    return Settings.model_validate(
        {
            "timezone": row.timezone,
            "slot_duration_minutes": row.slot_duration_minutes,
            "work_days": list(row.work_days or []),
            "work_start": row.work_start,
            "work_end": row.work_end,
            "breaks": list(row.breaks or []),
            "horizon_days": row.horizon_days,
            "prepayment_enabled": row.prepayment_enabled,
            "prepayment_amount": row.prepayment_amount,
            "payment_details": row.payment_details,
            "payment_recipient": row.payment_recipient,
            "payment_hold_minutes": row.payment_hold_minutes,
            "receipt_max_attempts": row.receipt_max_attempts,
            "client_reminder_enabled": row.client_reminder_enabled,
            "client_reminder_hours": row.client_reminder_hours,
            "auto_release_enabled": row.auto_release_enabled,
        },
        context={"saved": True},
    )


async def settings_row(session: AsyncSession, assistant_id: UUID) -> BookingSettings | None:
    return await session.scalar(
        select(BookingSettings).where(BookingSettings.assistant_id == assistant_id)
    )


async def load_settings(session: AsyncSession, assistant_id: UUID) -> Settings:
    return settings_from_row(await settings_row(session, assistant_id))


async def save_settings(session: AsyncSession, assistant_id: UUID, payload: Settings) -> Settings:
    """Сохраняет расписание ассистента; строки ещё нет — создаёт её."""
    row = await settings_row(session, assistant_id)
    values = {
        "timezone": payload.timezone,
        "slot_duration_minutes": payload.slot_duration_minutes,
        "work_days": list(payload.work_days),
        "work_start": payload.work_start,
        "work_end": payload.work_end,
        "breaks": [item.model_dump() for item in payload.breaks],
        "horizon_days": payload.horizon_days,
        "prepayment_enabled": payload.prepayment_enabled,
        "prepayment_amount": payload.prepayment_amount,
        "payment_details": payload.payment_details,
        "payment_recipient": payload.payment_recipient,
        "payment_hold_minutes": payload.payment_hold_minutes,
        "receipt_max_attempts": payload.receipt_max_attempts,
        "client_reminder_enabled": payload.client_reminder_enabled,
        "client_reminder_hours": payload.client_reminder_hours,
        "auto_release_enabled": payload.auto_release_enabled,
    }
    if row is None:
        row = BookingSettings(assistant_id=assistant_id, **values)
        session.add(row)
    else:
        for field, value in values.items():
            setattr(row, field, value)
    await session.commit()
    return settings_from_row(row)


# --- сетка -------------------------------------------------------------------


async def _occupied_slot_ids(session: AsyncSession, assistant_id: UUID) -> set[UUID]:
    """Слоты, занятые активными заявками: их сетка не удаляет и не переносит."""
    rows = await session.scalars(
        select(BookingAppointment).where(
            BookingAppointment.assistant_id == assistant_id,
            BookingAppointment.status.in_(ACTIVE_STATUSES),
        )
    )
    return {appointment.slot_id for appointment in rows}


async def regenerate_grid(
    session: AsyncSession,
    assistant_id: UUID,
    settings: Settings,
    *,
    now: datetime | None = None,
) -> tuple[int, int]:
    """Дозаполняет сетку на горизонт и убирает лишние свободные слоты.

    Ручные слоты и слоты с заявками не трогаются: удаляются только свободные
    слоты сетки в будущем, которых больше нет в расписании.
    """
    moment = ensure_utc(now or utcnow())
    tz = grid.zone(settings)
    today = moment.astimezone(tz).date()
    desired = grid.desired_slots(settings, today)
    day_start, _ = grid.day_bounds(today, tz)

    rows = list(
        await session.scalars(
            select(BookingSlot).where(
                BookingSlot.assistant_id == assistant_id,
                BookingSlot.starts_at >= day_start,
            )
        )
    )
    by_start = {slot.starts_at: slot for slot in rows}
    occupied = await _occupied_slot_ids(session, assistant_id)

    created = 0
    for starts_at, ends_at in desired.items():
        if starts_at <= moment:
            continue
        slot = by_start.get(starts_at)
        if slot is None:
            session.add(
                BookingSlot(
                    assistant_id=assistant_id,
                    starts_at=starts_at,
                    ends_at=ends_at,
                    status=SlotStatus.FREE,
                    source=SlotSource.GRID,
                )
            )
            created += 1
        elif (
            slot.source is SlotSource.GRID
            and slot.status is SlotStatus.FREE
            and slot.id not in occupied
            and slot.ends_at != ends_at
        ):
            # Шаг слота изменили: свободный слот сетки подтягивает новое окончание.
            slot.ends_at = ends_at

    removed = 0
    for slot in rows:
        if slot.source is not SlotSource.GRID or slot.status is not SlotStatus.FREE:
            continue
        if slot.id in occupied or slot.starts_at <= moment or slot.starts_at in desired:
            continue
        await session.delete(slot)
        removed += 1

    await session.commit()
    if created or removed:
        logger.info(
            "Записи: сетка ассистента %s обновлена (+%d, -%d)", assistant_id, created, removed
        )
    return created, removed


async def enabled_assistant_ids(session: AsyncSession) -> list[UUID]:
    """Ассистенты с установленным на проект и включённым модулем «Записи»."""
    installed = select(InstalledModule.workspace_id).where(
        InstalledModule.module_key == MODULE_KEY,
        InstalledModule.status == ModuleStatus.INSTALLED,
    )
    rows = await session.scalars(
        select(AssistantModule.assistant_id)
        .join(Assistant, Assistant.id == AssistantModule.assistant_id)
        .where(
            AssistantModule.module_key == MODULE_KEY,
            AssistantModule.enabled.is_(True),
            Assistant.workspace_id.in_(installed),
        )
    )
    return list(rows)


# --- слоты -------------------------------------------------------------------


async def slot_by_id(
    session: AsyncSession, assistant_id: UUID, slot_id: UUID
) -> BookingSlot | None:
    """Слот по идентификатору; чужой слот другого ассистента не возвращается."""
    slot = await session.get(BookingSlot, slot_id)
    return slot if slot is not None and slot.assistant_id == assistant_id else None


async def get_slot(session: AsyncSession, assistant_id: UUID, slot_id: UUID) -> BookingSlot:
    slot = await slot_by_id(session, assistant_id, slot_id)
    if slot is None:
        raise NotFoundError("Слот не найден", code="slot_not_found")
    return slot


async def occupying_appointments(
    session: AsyncSession, assistant_id: UUID, slot_ids: list[UUID]
) -> dict[UUID, BookingAppointment]:
    """Слот → заявка, которая его держит."""
    if not slot_ids:
        return {}
    rows = await session.scalars(
        select(BookingAppointment).where(
            BookingAppointment.assistant_id == assistant_id,
            BookingAppointment.status.in_(ACTIVE_STATUSES),
            BookingAppointment.slot_id.in_(slot_ids),
        )
    )
    return {appointment.slot_id: appointment for appointment in rows}


def brief(appointment: BookingAppointment) -> AppointmentBrief:
    return AppointmentBrief(
        id=appointment.id,
        status=appointment.status,
        client_name=appointment.client_name,
        client_contact=appointment.client_contact,
        client_channel=appointment.client_channel,
    )


async def list_slots(
    session: AsyncSession,
    assistant_id: UUID,
    settings: Settings,
    date_from: date,
    date_to: date,
) -> list[SlotView]:
    """Слоты периода в таймзоне ассистента вместе с занимающими их заявками."""
    start, end = grid.range_bounds(date_from, date_to, grid.zone(settings))
    slots = list(
        await session.scalars(
            select(BookingSlot)
            .where(
                BookingSlot.assistant_id == assistant_id,
                BookingSlot.starts_at >= start,
                BookingSlot.starts_at < end,
            )
            .order_by(BookingSlot.starts_at)
        )
    )
    by_slot = await occupying_appointments(session, assistant_id, [slot.id for slot in slots])
    return [
        SlotView(
            id=slot.id,
            starts_at=slot.starts_at,
            ends_at=slot.ends_at,
            status=slot.status,
            source=slot.source,
            appointment=brief(by_slot[slot.id]) if slot.id in by_slot else None,
        )
        for slot in slots
    ]


async def free_slots(
    session: AsyncSession,
    assistant_id: UUID,
    settings: Settings,
    date_from: date,
    date_to: date,
    *,
    now: datetime | None = None,
) -> list[BookingSlot]:
    """Свободные слоты периода, которые ещё не начались."""
    moment = ensure_utc(now or utcnow())
    start, end = grid.range_bounds(date_from, date_to, grid.zone(settings))
    start = max(start, moment)
    return list(
        await session.scalars(
            select(BookingSlot)
            .where(
                BookingSlot.assistant_id == assistant_id,
                BookingSlot.status == SlotStatus.FREE,
                BookingSlot.starts_at >= start,
                BookingSlot.starts_at < end,
            )
            .order_by(BookingSlot.starts_at)
        )
    )


async def free_days(
    session: AsyncSession,
    assistant_id: UUID,
    settings: Settings,
    *,
    limit: int = 10,
    now: datetime | None = None,
) -> list[date]:
    """Ближайшие дни со свободными слотами — для кнопок бота."""
    moment = ensure_utc(now or utcnow())
    tz = grid.zone(settings)
    today = moment.astimezone(tz).date()
    last_day = horizon_end(settings, today)
    slots = await free_slots(session, assistant_id, settings, today, last_day, now=moment)
    days: list[date] = []
    for slot in slots:
        day = slot.starts_at.astimezone(tz).date()
        if day in days:
            continue
        days.append(day)
        if len(days) >= limit:
            break
    return days


def horizon_end(settings: Settings, day: date) -> date:
    """Последний день горизонта записи: `horizon_days` локальных дней начиная с `day`."""
    return day + timedelta(days=max(settings.horizon_days, 1) - 1)


async def free_slots_of_day(
    session: AsyncSession,
    assistant_id: UUID,
    settings: Settings,
    day: date,
    *,
    now: datetime | None = None,
) -> list[BookingSlot]:
    """Свободные слоты одного локального дня ассистента."""
    return await free_slots(session, assistant_id, settings, day, day, now=now)


async def slot_by_start(
    session: AsyncSession, assistant_id: UUID, starts_at: datetime
) -> BookingSlot | None:
    """Слот по времени начала: пара (ассистент, начало) уникальна."""
    return await session.scalar(
        select(BookingSlot).where(
            BookingSlot.assistant_id == assistant_id,
            BookingSlot.starts_at == ensure_utc(starts_at),
        )
    )


async def _claim_slot(
    session: AsyncSession, slot_id: UUID, expected: SlotStatus, target: SlotStatus
) -> bool:
    """Условный переход статуса слота: `False`, если статус уже другой."""
    result = await session.execute(
        update(BookingSlot)
        .where(BookingSlot.id == slot_id, BookingSlot.status == expected)
        .values(status=target, updated_at=utcnow())
    )
    return result.rowcount == 1


async def _free_slot(session: AsyncSession, slot_id: UUID | None) -> None:
    """Слот снова свободен: занятость заявкой снимается вместе с заявкой."""
    if slot_id is None:
        return
    await session.execute(
        update(BookingSlot)
        .where(
            BookingSlot.id == slot_id,
            BookingSlot.status != SlotStatus.FREE,
        )
        .values(status=SlotStatus.FREE, updated_at=utcnow())
    )


async def create_manual_slot(
    session: AsyncSession,
    assistant_id: UUID,
    settings: Settings,
    starts_at: datetime,
    ends_at: datetime | None = None,
) -> BookingSlot:
    """Слот вне сетки: окончание по умолчанию — плюс шаг слота."""
    starts = ensure_utc(starts_at)
    ends = (
        ensure_utc(ends_at)
        if ends_at is not None
        else starts + timedelta(minutes=settings.slot_duration_minutes)
    )
    if ends <= starts:
        raise ValidationFailedError("Окончание слота должно быть позже начала")
    overlap = await session.scalar(
        select(BookingSlot.id)
        .where(
            BookingSlot.assistant_id == assistant_id,
            BookingSlot.starts_at < ends,
            BookingSlot.ends_at > starts,
        )
        .limit(1)
    )
    if overlap is not None:
        raise slot_conflict()
    slot = BookingSlot(
        assistant_id=assistant_id,
        starts_at=starts,
        ends_at=ends,
        status=SlotStatus.FREE,
        source=SlotSource.MANUAL,
    )
    session.add(slot)
    await session.commit()
    return slot


async def close_slot(session: AsyncSession, assistant_id: UUID, slot_id: UUID) -> BookingSlot:
    """Ручная блокировка: закрывается только свободный слот."""
    slot = await get_slot(session, assistant_id, slot_id)
    if not await _claim_slot(session, slot.id, SlotStatus.FREE, SlotStatus.CLOSED):
        raise slot_not_free()
    await session.commit()
    await session.refresh(slot)
    return slot


async def release_slot(
    session: AsyncSession,
    assistant: Assistant,
    slot_id: UUID,
    *,
    actor_user_id: UUID | None = None,
    factory: TelegramClientFactory | None = None,
    reason: str | None = None,
) -> BookingSlot:
    """Освобождение слота админом: активная заявка отменяется, слот становится free."""
    slot = await get_slot(session, assistant.id, slot_id)
    holding = await occupying_appointments(session, assistant.id, [slot.id])
    for appointment in holding.values():
        await _cancel(
            session,
            appointment,
            kind=EventKind.RELEASED,
            actor=EventActor.ADMIN,
            actor_user_id=actor_user_id,
            reason=reason,
            factory=factory,
            notify_admins=False,
            assistant=assistant,
            text="Запись снята администратором: слот освобождён, выберите другое время.",
        )
    await _free_slot(session, slot.id)
    await session.commit()
    await session.refresh(slot)
    return slot


# --- диалог записи -----------------------------------------------------------


def normalize_phone(value: str | None) -> str | None:
    """Телефон вида +79990001122; пустое или неверное значение — `None`."""
    if not value:
        return None
    cleaned = PHONE_SEPARATORS.sub("", value.strip())
    if not PHONE_PATTERN.match(cleaned):
        return None
    return cleaned


async def get_dialog(
    session: AsyncSession,
    assistant_id: UUID,
    channel: Channel,
    external_user_id: str,
) -> BookingDialog | None:
    """Незаконченный диалог записи клиента в канале."""
    return await session.scalar(
        select(BookingDialog).where(
            BookingDialog.assistant_id == assistant_id,
            BookingDialog.channel == channel,
            BookingDialog.external_user_id == external_user_id,
        )
    )


async def start_dialog(
    session: AsyncSession,
    assistant_id: UUID,
    *,
    channel: Channel,
    external_user_id: str,
    chat_id: int | None,
    slot_id: UUID,
    ask_comment: bool = True,
) -> BookingDialog:
    """Начинает диалог на выбранном слоте; прежний диалог того же клиента заменяется."""
    dialog = await get_dialog(session, assistant_id, channel, external_user_id)
    if dialog is None:
        dialog = BookingDialog(
            assistant_id=assistant_id,
            channel=channel,
            external_user_id=external_user_id,
            chat_id=chat_id,
            slot_id=slot_id,
            step=DialogStep.NAME,
            ask_comment=ask_comment,
        )
        session.add(dialog)
    else:
        dialog.chat_id = chat_id
        dialog.slot_id = slot_id
        dialog.step = DialogStep.NAME
        dialog.ask_comment = ask_comment
        dialog.client_name = None
        dialog.client_contact = None
        dialog.comment = None
    await session.commit()
    return dialog


async def save_dialog(session: AsyncSession, dialog: BookingDialog, **fields) -> BookingDialog:
    for field, value in fields.items():
        setattr(dialog, field, value)
    await session.commit()
    return dialog


async def clear_dialog(session: AsyncSession, dialog: BookingDialog | None) -> None:
    if dialog is None:
        return
    await session.delete(dialog)
    await session.commit()


async def other_times_markup(session: AsyncSession, assistant_id: UUID) -> dict | None:
    """Кнопки ближайших свободных дат: клиенту предлагаем выбрать другое время."""
    settings = await load_settings(session, assistant_id)
    days = await free_days(session, assistant_id, settings, limit=notify.MAX_DATE_BUTTONS)
    if not days:
        return None
    return notify.inline_markup(notify.date_buttons(days), size=notify.DATE_BUTTONS_PER_ROW)


# --- заявки ------------------------------------------------------------------


async def log_event(
    session: AsyncSession,
    appointment: BookingAppointment,
    kind: EventKind,
    actor: EventActor,
    *,
    actor_user_id: UUID | None = None,
    payload: dict | None = None,
) -> BookingAppointmentEvent:
    event = BookingAppointmentEvent(
        appointment_id=appointment.id,
        kind=kind,
        actor=actor,
        actor_user_id=actor_user_id,
        payload=dict(payload or {}),
    )
    session.add(event)
    return event


async def get_appointment(
    session: AsyncSession,
    assistant_id: UUID,
    appointment_id: UUID,
    *,
    channel: Channel | None = None,
    external_user_id: str | None = None,
) -> BookingAppointment:
    """Заявка ассистента; чужая заявка клиента неотличима от несуществующей."""
    appointment = await session.get(BookingAppointment, appointment_id)
    if appointment is None or appointment.assistant_id != assistant_id:
        raise appointment_not_found()
    if channel is not None and appointment.client_channel is not channel:
        raise appointment_not_found()
    if external_user_id is not None and appointment.client_external_id != external_user_id:
        raise appointment_not_found()
    return appointment


async def create_appointment(
    session: AsyncSession,
    assistant: Assistant,
    *,
    slot_id: UUID,
    channel: Channel,
    external_user_id: str,
    client_name: str,
    client_contact: str | None,
    comment: str | None = None,
    now: datetime | None = None,
    factory: TelegramClientFactory | None = None,
    notify_admins: bool = True,
) -> BookingAppointment:
    """Создаёт заявку и занимает слот атомарно.

    С предоплатой заявка ждёт оплату, а слот держится за клиентом до
    `payment_deadline`; без предоплаты запись сразу боевая (`booked`).

    `notify_admins=False` нужен боту: он сам отправляет карточку и знает её итог,
    чтобы не обещать клиенту доставку, когда админам ничего не ушло.
    """
    moment = ensure_utc(now or utcnow())
    settings = await load_settings(session, assistant.id)
    slot = await get_slot(session, assistant.id, slot_id)
    if slot.starts_at <= moment:
        raise slot_unavailable("Слот уже прошёл, выберите другое время")
    prepayment = settings.prepayment_enabled
    if prepayment and not settings.payment_details.strip():
        # Заглушку вместо реквизитов клиент не получает: без них оплатить нечего.
        raise ValidationFailedError(PAYMENT_NOT_CONFIGURED_TEXT, code="payment_not_configured")
    target = SlotStatus.HELD if prepayment else SlotStatus.BUSY
    if not await _claim_slot(session, slot.id, SlotStatus.FREE, target):
        raise slot_unavailable()
    deadline = None
    if prepayment:
        # Оплатить можно не позже начала слота, даже если срок удержания длиннее.
        deadline = min(
            moment + timedelta(minutes=settings.payment_hold_minutes),
            ensure_utc(slot.starts_at),
        )
    appointment = BookingAppointment(
        assistant_id=assistant.id,
        slot_id=slot.id,
        status=AppointmentStatus.AWAITING_PAYMENT if prepayment else AppointmentStatus.BOOKED,
        client_channel=channel,
        client_external_id=external_user_id,
        client_name=client_name,
        client_contact=client_contact,
        comment=comment,
        amount=settings.prepayment_amount if prepayment else None,
        payment_deadline=deadline,
    )
    session.add(appointment)
    await session.flush()
    await log_event(
        session,
        appointment,
        EventKind.CREATED,
        EventActor.CLIENT,
        payload={
            "slot_id": str(slot.id),
            "channel": str(channel),
            "amount": appointment.amount,
        },
    )
    await session.commit()
    if notify_admins and appointment.status is AppointmentStatus.BOOKED:
        await notify.notify_admins(session, assistant, appointment, kind="created", factory=factory)
    return appointment


async def awaiting_payment_appointment(
    session: AsyncSession,
    assistant_id: UUID,
    *,
    channel: Channel,
    external_user_id: str,
) -> BookingAppointment | None:
    """Заявка клиента, которая ждёт оплату: второй записи у него быть не должно."""
    return await session.scalar(
        select(BookingAppointment)
        .where(
            BookingAppointment.assistant_id == assistant_id,
            BookingAppointment.client_channel == channel,
            BookingAppointment.client_external_id == external_user_id,
            BookingAppointment.status == AppointmentStatus.AWAITING_PAYMENT,
        )
        .order_by(BookingAppointment.created_at)
        .limit(1)
    )


async def _cancel(
    session: AsyncSession,
    appointment: BookingAppointment,
    *,
    kind: EventKind,
    actor: EventActor,
    actor_user_id: UUID | None = None,
    reason: str | None = None,
    factory: TelegramClientFactory | None = None,
    notify_admins: bool = True,
    assistant: Assistant | None = None,
    text: str | None = None,
) -> BookingAppointment:
    """Отмена заявки: слот освобождается, событие и уведомления по каналу."""
    await _free_slot(session, appointment.slot_id)
    appointment.status = AppointmentStatus.CANCELLED
    await log_event(
        session,
        appointment,
        kind,
        actor,
        actor_user_id=actor_user_id,
        payload={"reason": reason} if reason else None,
    )
    await session.commit()
    if assistant is not None and text is not None:
        await notify.notify_client(session, assistant, appointment, text, factory=factory)
    if assistant is not None and notify_admins:
        await notify.notify_admins(
            session, assistant, appointment, kind="cancelled", factory=factory
        )
    return appointment


async def cancel_appointment(
    session: AsyncSession,
    assistant: Assistant,
    appointment_id: UUID,
    *,
    reason: str | None = None,
    actor: EventActor = EventActor.ADMIN,
    actor_user_id: UUID | None = None,
    channel: Channel | None = None,
    external_user_id: str | None = None,
    factory: TelegramClientFactory | None = None,
) -> BookingAppointment:
    """Отмена админом или клиентом: слот освобождается сразу."""
    appointment = await get_appointment(
        session,
        assistant.id,
        appointment_id,
        channel=channel,
        external_user_id=external_user_id,
    )
    if appointment.status not in ACTIVE_STATUSES:
        raise invalid_status("Заявка уже неактивна")
    text = "Запись отменена." if actor is EventActor.CLIENT else "Запись отменена администратором."
    return await _cancel(
        session,
        appointment,
        kind=EventKind.CANCELLED,
        actor=actor,
        actor_user_id=actor_user_id,
        reason=reason,
        factory=factory,
        notify_admins=actor is EventActor.CLIENT,
        assistant=assistant,
        text=text,
    )


async def reschedule_appointment(
    session: AsyncSession,
    assistant: Assistant,
    appointment_id: UUID,
    *,
    slot_id: UUID,
    channel: Channel,
    external_user_id: str,
    factory: TelegramClientFactory | None = None,
    notify_admins: bool = True,
    now: datetime | None = None,
) -> BookingAppointment:
    """Перенос клиентом: сразу на свободный слот, старый освобождается.

    Ждущая оплаты заявка держит новый слот как `held` (срок оплаты не меняется),
    записанная — как `busy`. Согласовывать перенос не с кем: он уже случился.
    """
    moment = ensure_utc(now or utcnow())
    appointment = await get_appointment(
        session,
        assistant.id,
        appointment_id,
        channel=channel,
        external_user_id=external_user_id,
    )
    if appointment.status not in ACTIVE_STATUSES:
        raise invalid_status("Перенести можно только активную запись")
    slot = await get_slot(session, assistant.id, slot_id)
    if slot.id == appointment.slot_id:
        raise slot_unavailable("Это то же время, выберите другое")
    if slot.starts_at <= moment:
        raise slot_unavailable("Слот уже прошёл, выберите другое время")
    target = (
        SlotStatus.HELD
        if appointment.status is AppointmentStatus.AWAITING_PAYMENT
        else SlotStatus.BUSY
    )
    if not await _claim_slot(session, slot.id, SlotStatus.FREE, target):
        raise slot_unavailable()
    old_slot_id = appointment.slot_id
    await _free_slot(session, old_slot_id)
    appointment.slot_id = slot.id
    await log_event(
        session,
        appointment,
        EventKind.RESCHEDULED,
        EventActor.CLIENT,
        payload={"from_slot_id": str(old_slot_id), "to_slot_id": str(slot.id)},
    )
    await session.commit()
    if notify_admins:
        await notify.notify_admins(
            session, assistant, appointment, kind="reschedule", factory=factory
        )
    return appointment


def appointment_view(
    appointment: BookingAppointment,
    slot: BookingSlot,
) -> AppointmentView:
    return AppointmentView(
        id=appointment.id,
        status=appointment.status,
        client_name=appointment.client_name,
        client_contact=appointment.client_contact,
        client_channel=appointment.client_channel,
        slot=SlotRef(id=slot.id, starts_at=slot.starts_at, ends_at=slot.ends_at),
        comment=appointment.comment,
        amount=appointment.amount,
        payment_deadline=appointment.payment_deadline,
        paid_at=appointment.paid_at,
        receipt_attempts=appointment.receipt_attempts,
        receipt_review=appointment.receipt_review,
        receipt_check=(
            ReceiptCheck.model_validate(appointment.receipt_check)
            if appointment.receipt_check
            else None
        ),
        created_at=appointment.created_at,
        updated_at=appointment.updated_at,
    )


async def appointment_views(
    session: AsyncSession, appointments: list[BookingAppointment]
) -> list[AppointmentView]:
    """Заявки со слотами: слоты читаются одним запросом на список."""
    slot_ids = {appointment.slot_id for appointment in appointments}
    slots: dict[UUID, BookingSlot] = {}
    if slot_ids:
        rows = await session.scalars(
            select(BookingSlot)
            .where(BookingSlot.id.in_(slot_ids))
            .execution_options(populate_existing=True)
        )
        slots = {slot.id: slot for slot in rows}
    views: list[AppointmentView] = []
    for appointment in appointments:
        slot = slots.get(appointment.slot_id)
        if slot is None:  # слот удалён вместе с историей — заявка не показывается
            continue
        views.append(appointment_view(appointment, slot))
    return views


async def list_appointments(
    session: AsyncSession,
    assistant_id: UUID,
    settings: Settings,
    *,
    status: AppointmentStatus | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    channel: Channel | None = None,
    external_user_id: str | None = None,
    now: datetime | None = None,
) -> list[AppointmentView]:
    """Заявки ассистента; период задан локальными днями ассистента и по слоту."""
    query = select(BookingAppointment).join(
        BookingSlot, BookingSlot.id == BookingAppointment.slot_id
    )
    query = query.where(BookingAppointment.assistant_id == assistant_id)
    if status is not None:
        query = query.where(BookingAppointment.status == status)
    if channel is not None:
        query = query.where(BookingAppointment.client_channel == channel)
    if external_user_id is not None:
        query = query.where(BookingAppointment.client_external_id == external_user_id)
    if date_from is not None or date_to is not None:
        tz = grid.zone(settings)
        today = ensure_utc(now or utcnow()).astimezone(tz).date()
        start, _ = grid.day_bounds(date_from or today, tz)
        _, end = grid.day_bounds(date_to or date_from or today, tz)
        query = query.where(BookingSlot.starts_at >= start, BookingSlot.starts_at < end)
    query = query.order_by(BookingSlot.starts_at)
    appointments = list(await session.scalars(query))
    return await appointment_views(session, appointments)


async def event_views_map(
    session: AsyncSession, appointment_ids: list[UUID]
) -> dict[UUID, list[AppointmentEventView]]:
    """События заявок одним запросом: журнал для публичного API."""
    if not appointment_ids:
        return {}
    rows = await session.scalars(
        select(BookingAppointmentEvent)
        .where(BookingAppointmentEvent.appointment_id.in_(appointment_ids))
        .order_by(BookingAppointmentEvent.created_at, BookingAppointmentEvent.id)
    )
    events: dict[UUID, list[AppointmentEventView]] = {}
    for row in rows:
        events.setdefault(row.appointment_id, []).append(
            AppointmentEventView(
                id=row.id,
                kind=row.kind,
                actor=row.actor,
                actor_user_id=row.actor_user_id,
                payload=dict(row.payload or {}),
                created_at=row.created_at,
            )
        )
    return events


async def public_appointment_views(
    session: AsyncSession,
    appointments: list[BookingAppointment],
    *,
    settings: Settings,
) -> list[PublicAppointment]:
    """Заявки для публичного API вместе с журналом событий и реквизитами оплаты."""
    views = await appointment_views(session, appointments)
    events = await event_views_map(session, [view.id for view in views])
    return [
        PublicAppointment(
            **view.model_dump(),
            events=events.get(view.id, []),
            payment=payment_info(view, settings),
        )
        for view in views
    ]


def payment_info(view: AppointmentView, settings: Settings) -> PaymentInfo | None:
    """Реквизиты предоплаты для клиента: только пока заявка ждёт оплату."""
    if view.status is not AppointmentStatus.AWAITING_PAYMENT:
        return None
    if view.amount is None or view.payment_deadline is None:
        return None
    return PaymentInfo(
        amount=view.amount,
        details=settings.payment_details,
        recipient=settings.payment_recipient,
        deadline=view.payment_deadline,
    )


async def appointment_events(
    session: AsyncSession, appointment_id: UUID
) -> list[AppointmentEventView]:
    rows = await session.scalars(
        select(BookingAppointmentEvent)
        .where(BookingAppointmentEvent.appointment_id == appointment_id)
        .order_by(BookingAppointmentEvent.created_at, BookingAppointmentEvent.id)
    )
    return [
        AppointmentEventView(
            id=row.id,
            kind=row.kind,
            actor=row.actor,
            actor_user_id=row.actor_user_id,
            payload=dict(row.payload or {}),
            created_at=row.created_at,
        )
        for row in rows
    ]


@dataclass(frozen=True)
class ReceiptOutcome:
    """Итог приёма чека: вердикт, причина и что стало с заявкой."""

    verdict: str
    reason: str | None
    appointment: BookingAppointment
    # Сбой проверки: попытка не тратится, клиент присылает чек ещё раз.
    failure: bool = False
    # Попытки кончились: запись снята.
    cancelled: bool = False
    # Автопроверка исчерпана: чек ждёт ручного разбора, запись не подтверждена.
    review: bool = False


def check_payload(
    verdict: str,
    reason: str | None,
    data: receipt.ReceiptData | None,
    moment: datetime,
) -> dict:
    """Разбор чека для `receipt_check`: вердикт, сумма, получатель и даты."""
    return {
        "verdict": verdict,
        "reason": reason,
        "amount": data.amount if data is not None else None,
        "recipient": (data.recipient_name or data.recipient_account_tail)
        if data is not None
        else None,
        "paid_at": data.paid_at.isoformat() if data is not None and data.paid_at else None,
        "checked_at": moment.isoformat(),
    }


async def _receipt_used_elsewhere(
    session: AsyncSession, appointment_id: UUID, file_unique_id: str
) -> bool:
    """Тот же файл чека уже приложен к другой заявке — второй раз он не пройдёт."""
    if not file_unique_id:
        return False
    found = await session.scalar(
        select(BookingAppointment.id)
        .where(
            BookingAppointment.receipt_file_unique_id == file_unique_id,
            BookingAppointment.id != appointment_id,
        )
        .limit(1)
    )
    return found is not None


async def submit_receipt(
    session: AsyncSession,
    assistant: Assistant,
    appointment_id: UUID,
    *,
    chat: ChatModel,
    data: bytes,
    mime_type: str,
    file_unique_id: str,
    receipt_file: receipt.ReceiptFile | None = None,
    now: datetime | None = None,
    factory: TelegramClientFactory | None = None,
) -> ReceiptOutcome:
    """Проверяет чек и двигает заявку: оплата получена или причина отказа.

    Сбой модели или сети попытку не тратит: клиент присылает чек ещё раз.
    """
    moment = ensure_utc(now or utcnow())
    appointment = await get_appointment(session, assistant.id, appointment_id)
    if appointment.status is not AppointmentStatus.AWAITING_PAYMENT:
        raise invalid_status("Заявка не ждёт оплату")
    settings = await load_settings(session, assistant.id)
    if await _receipt_used_elsewhere(session, appointment.id, file_unique_id):
        return await _reject_receipt(
            session,
            assistant,
            appointment,
            settings,
            reason=receipt.REASON_DUPLICATE,
            data=None,
            file_unique_id=file_unique_id,
            moment=moment,
            receipt_file=receipt_file,
            factory=factory,
        )
    tz = grid.zone(settings)
    config = get_settings()
    try:
        parsed = await receipt.analyze(
            chat,
            model=config.llm_chat_model,
            vision_model=config.llm_vision_model,
            fallback_models=config.llm_vision_fallback_models,
            tz=tz,
            data=data,
            mime_type=mime_type,
        )
    except receipt.ReceiptUnreadableError as exc:
        return await _reject_receipt(
            session,
            assistant,
            appointment,
            settings,
            reason=exc.message,
            data=None,
            file_unique_id=file_unique_id,
            moment=moment,
            receipt_file=receipt_file,
            factory=factory,
            # Файл не читается после повторов клиента: терять запись из-за блика глупо.
            review_on_last_attempt=True,
        )
    except Exception:
        logger.warning("Записи: чек заявки %s не проверен", appointment.id, exc_info=True)
        return await _receipt_failed(
            session,
            assistant,
            appointment,
            settings,
            file_unique_id=file_unique_id,
            moment=moment,
            receipt_file=receipt_file,
            factory=factory,
        )
    verdict = receipt.check(
        parsed,
        amount=appointment.amount or 0,
        recipient=settings.payment_recipient,
        details=settings.payment_details,
        created_at=appointment.created_at,
        now=moment,
        tz=tz,
    )
    if verdict.accepted:
        return await _accept_receipt(
            session,
            assistant,
            appointment,
            settings,
            data=parsed,
            file_unique_id=file_unique_id,
            moment=moment,
            receipt_file=receipt_file,
            factory=factory,
        )
    return await _reject_receipt(
        session,
        assistant,
        appointment,
        settings,
        reason=verdict.reason or receipt.REASON_NOT_RECEIPT,
        data=parsed,
        file_unique_id=file_unique_id,
        moment=moment,
        receipt_file=receipt_file,
        factory=factory,
    )


async def _accept_receipt(
    session: AsyncSession,
    assistant: Assistant,
    appointment: BookingAppointment,
    settings: Settings,
    *,
    data: receipt.ReceiptData,
    file_unique_id: str,
    moment: datetime,
    receipt_file: receipt.ReceiptFile | None,
    factory: TelegramClientFactory | None,
) -> ReceiptOutcome:
    """Чек прошёл: запись становится боевой, клиент и админы получают итог."""
    if not await _claim_slot(session, appointment.slot_id, SlotStatus.HELD, SlotStatus.BUSY):
        raise invalid_status("Слот уже не ждёт оплаты")
    appointment.status = AppointmentStatus.BOOKED
    appointment.paid_at = moment
    appointment.receipt_file_unique_id = file_unique_id or None
    appointment.receipt_check = check_payload("accepted", None, data, moment)
    appointment.receipt_review = False
    appointment.receipt_failures = 0
    await log_event(
        session,
        appointment,
        EventKind.RECEIPT_RECEIVED,
        EventActor.CLIENT,
        payload={"file_unique_id": file_unique_id, "amount": data.amount},
    )
    await log_event(
        session,
        appointment,
        EventKind.PAID,
        EventActor.CLIENT,
        payload={"amount": data.amount, "paid_at": moment.isoformat()},
    )
    await session.commit()
    tz = grid.zone(settings)
    slot = await session.get(BookingSlot, appointment.slot_id)
    await notify.notify_client(
        session,
        assistant,
        appointment,
        PAID_TEXT.format(moment=notify.format_moment(slot.starts_at, tz), timezone=tz.key),
        factory=factory,
        reply_markup=notify.inline_markup(notify.records_button(), size=1),
    )
    await notify.notify_admins(
        session, assistant, appointment, kind="paid", factory=factory, receipt=receipt_file
    )
    return ReceiptOutcome("accepted", None, appointment)


async def _reject_receipt(
    session: AsyncSession,
    assistant: Assistant,
    appointment: BookingAppointment,
    settings: Settings,
    *,
    reason: str,
    data: receipt.ReceiptData | None,
    file_unique_id: str,
    moment: datetime,
    receipt_file: receipt.ReceiptFile | None,
    factory: TelegramClientFactory | None,
    review_on_last_attempt: bool = False,
) -> ReceiptOutcome:
    """Чек не прошёл: попытка тратится, на последней запись снимается."""
    appointment.receipt_attempts += 1
    if review_on_last_attempt and appointment.receipt_attempts >= settings.receipt_max_attempts:
        # Нечитаемый файл на последней попытке: снимать запись не за что, нужен человек.
        return await _needs_review(
            session,
            assistant,
            appointment,
            settings,
            reason=reason,
            data=data,
            file_unique_id=file_unique_id,
            moment=moment,
            receipt_file=receipt_file,
            factory=factory,
        )
    appointment.receipt_file_unique_id = file_unique_id or None
    appointment.receipt_check = check_payload("rejected", reason, data, moment)
    appointment.receipt_failures = 0
    await log_event(
        session,
        appointment,
        EventKind.RECEIPT_REJECTED,
        EventActor.CLIENT,
        payload={"reason": reason, "attempt": appointment.receipt_attempts},
    )
    cancelled = appointment.receipt_attempts >= settings.receipt_max_attempts
    if cancelled:
        await _free_slot(session, appointment.slot_id)
        appointment.status = AppointmentStatus.CANCELLED
        await log_event(
            session,
            appointment,
            EventKind.CANCELLED,
            EventActor.SYSTEM,
            payload={"reason": reason, "attempts": appointment.receipt_attempts},
        )
    await session.commit()
    text = RECEIPT_LIMIT_TEXT.format(attempts=appointment.receipt_attempts) if cancelled else reason
    await notify.notify_client(session, assistant, appointment, text, factory=factory)
    await notify.notify_admins(
        session,
        assistant,
        appointment,
        kind="receipt_rejected",
        factory=factory,
        reason=reason,
        receipt=receipt_file,
    )
    return ReceiptOutcome("rejected", reason, appointment, cancelled=cancelled)


async def _receipt_failed(
    session: AsyncSession,
    assistant: Assistant,
    appointment: BookingAppointment,
    settings: Settings,
    *,
    file_unique_id: str,
    moment: datetime,
    receipt_file: receipt.ReceiptFile | None,
    factory: TelegramClientFactory | None,
) -> ReceiptOutcome:
    """Сбой проверки: попытка не тратится; второй сбой подряд уходит человеку."""
    appointment.receipt_failures += 1
    if appointment.receipt_failures >= RECEIPT_REVIEW_FAILURES:
        return await _needs_review(
            session,
            assistant,
            appointment,
            settings,
            reason=RECEIPT_FAILED_TEXT,
            data=None,
            file_unique_id=file_unique_id,
            moment=moment,
            receipt_file=receipt_file,
            factory=factory,
        )
    appointment.receipt_file_unique_id = file_unique_id or appointment.receipt_file_unique_id
    await session.commit()
    await notify.notify_client(
        session, assistant, appointment, RECEIPT_FAILED_TEXT, factory=factory
    )
    return ReceiptOutcome("rejected", RECEIPT_FAILED_TEXT, appointment, failure=True)


async def _needs_review(
    session: AsyncSession,
    assistant: Assistant,
    appointment: BookingAppointment,
    settings: Settings,
    *,
    reason: str,
    data: receipt.ReceiptData | None,
    file_unique_id: str,
    moment: datetime,
    receipt_file: receipt.ReceiptFile | None,
    factory: TelegramClientFactory | None,
) -> ReceiptOutcome:
    """Автопроверка исчерпана: запись ждёт ручного разбора, слот и срок те же.

    Подтверждения здесь нет: текст клиенту говорит правду — запись пока не
    подтверждена. Ручной разбор ограничен сроком оплаты: слот держать бесконечно
    нельзя, а исключение не должно становиться штатным путём.
    """
    appointment.receipt_review = True
    appointment.receipt_file_unique_id = file_unique_id or appointment.receipt_file_unique_id
    appointment.receipt_check = check_payload("rejected", RECEIPT_REVIEW_REASON, data, moment)
    await log_event(
        session,
        appointment,
        EventKind.RECEIPT_NEEDS_REVIEW,
        EventActor.SYSTEM,
        payload={
            "reason": reason,
            "file_unique_id": file_unique_id,
            "attempts": appointment.receipt_attempts,
            "failures": appointment.receipt_failures,
        },
    )
    await session.commit()
    tz = grid.zone(settings)
    text = (
        RECEIPT_REVIEW_TEXT.format(
            deadline=notify.format_moment(appointment.payment_deadline, tz), timezone=tz.key
        )
        if appointment.payment_deadline is not None
        else RECEIPT_REVIEW_SHORT_TEXT
    )
    await notify.notify_client(session, assistant, appointment, text, factory=factory)
    await notify.notify_admins(
        session,
        assistant,
        appointment,
        kind="receipt_needs_review",
        factory=factory,
        reason=reason,
        receipt=receipt_file,
    )
    return ReceiptOutcome("rejected", text, appointment, review=True)


async def accept_receipt_review(
    session: AsyncSession,
    assistant: Assistant,
    appointment_id: UUID,
    *,
    reason: str,
    actor_user_id: UUID | None = None,
    now: datetime | None = None,
    factory: TelegramClientFactory | None = None,
) -> BookingAppointment:
    """Ручное принятие чека — единственное действие человека и только по исключению.

    Запись становится боевой, слот занятым, в журнал пишется событие
    `receipt_accepted_manually` с причиной и автором. Чек клиенту не пересылается:
    он получает подтверждение записи.
    """
    moment = ensure_utc(now or utcnow())
    appointment = await get_appointment(session, assistant.id, appointment_id)
    if appointment.status is not AppointmentStatus.AWAITING_PAYMENT:
        raise invalid_status("Принять чек можно только у записи, которая ждёт оплату")
    if not await _claim_slot(session, appointment.slot_id, SlotStatus.HELD, SlotStatus.BUSY):
        raise invalid_status("Слот уже не ждёт оплаты")
    appointment.status = AppointmentStatus.BOOKED
    appointment.paid_at = moment
    appointment.receipt_review = False
    appointment.receipt_failures = 0
    await log_event(
        session,
        appointment,
        EventKind.RECEIPT_ACCEPTED_MANUALLY,
        EventActor.ADMIN,
        actor_user_id=actor_user_id,
        payload={"reason": reason},
    )
    await session.commit()
    settings = await load_settings(session, assistant.id)
    tz = grid.zone(settings)
    slot = await session.get(BookingSlot, appointment.slot_id)
    await notify.notify_client(
        session,
        assistant,
        appointment,
        PAID_TEXT.format(moment=notify.format_moment(slot.starts_at, tz), timezone=tz.key),
        factory=factory,
        reply_markup=notify.inline_markup(notify.records_button(), size=1),
    )
    return appointment


async def expire_appointment(
    session: AsyncSession,
    appointment: BookingAppointment,
    *,
    now: datetime | None = None,
) -> bool:
    """Истечение срока оплаты: условный переход, слот свободен, событие `expired`."""
    moment = ensure_utc(now or utcnow())
    result = await session.execute(
        update(BookingAppointment)
        .where(
            BookingAppointment.id == appointment.id,
            BookingAppointment.status == AppointmentStatus.AWAITING_PAYMENT,
        )
        .values(status=AppointmentStatus.EXPIRED, updated_at=moment)
    )
    if result.rowcount != 1:
        return False
    appointment.status = AppointmentStatus.EXPIRED
    await _free_slot(session, appointment.slot_id)
    await log_event(session, appointment, EventKind.EXPIRED, EventActor.SYSTEM)
    await session.commit()
    return True
