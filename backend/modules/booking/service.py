"""Доменная логика модуля «Записи»: настройки, сетка, слоты и заявки.

Занятие слота всегда идёт условным `UPDATE ... WHERE status = 'free'` с проверкой
`rowcount`: два клиента на один слот не проходят, второй получает 409
`slot_unavailable`. Настройки расписания и сетка живут в таймзоне ассистента, а в
базе все времена — UTC.
"""

import logging
import re
from datetime import date, datetime, timedelta
from uuid import UUID

from sqlalchemy import or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ConflictError, NotFoundError, ValidationFailedError
from app.core.modules.models import AssistantModule, InstalledModule
from app.modules.assistants.models import Assistant
from app.modules.telegram.deps import TelegramClientFactory
from app.shared.enums import Channel, ModuleStatus
from app.shared.time import ensure_utc, utcnow

from . import grid, notify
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
    PublicAppointment,
    Settings,
    SlotRef,
    SlotView,
)

logger = logging.getLogger(__name__)

MODULE_KEY = "booking"
# Телефон: 10–15 цифр, международный «+» и разделители не мешают.
PHONE_PATTERN = re.compile(r"^\+?\d{10,15}$")
PHONE_SEPARATORS = re.compile(r"[\s\-()]")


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
    return Settings(
        timezone=row.timezone,
        slot_duration_minutes=row.slot_duration_minutes,
        work_days=list(row.work_days or []),
        work_start=row.work_start,
        work_end=row.work_end,
        breaks=list(row.breaks or []),
        horizon_days=row.horizon_days,
        pending_reminder_minutes=row.pending_reminder_minutes,
        client_reminder_enabled=row.client_reminder_enabled,
        client_reminder_hours=row.client_reminder_hours,
        auto_release_enabled=row.auto_release_enabled,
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
        "pending_reminder_minutes": payload.pending_reminder_minutes,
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
    occupied: set[UUID] = set()
    for appointment in rows:
        occupied.add(appointment.slot_id)
        if appointment.pending_slot_id is not None:
            occupied.add(appointment.pending_slot_id)
    return occupied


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


async def get_slot(session: AsyncSession, assistant_id: UUID, slot_id: UUID) -> BookingSlot:
    slot = await session.get(BookingSlot, slot_id)
    if slot is None or slot.assistant_id != assistant_id:
        raise NotFoundError("Слот не найден", code="slot_not_found")
    return slot


async def occupying_appointments(
    session: AsyncSession, assistant_id: UUID, slot_ids: list[UUID]
) -> dict[UUID, BookingAppointment]:
    """Слот → заявка, которая его держит (у переноса держатся оба слота)."""
    if not slot_ids:
        return {}
    rows = await session.scalars(
        select(BookingAppointment).where(
            BookingAppointment.assistant_id == assistant_id,
            BookingAppointment.status.in_(ACTIVE_STATUSES),
            or_(
                BookingAppointment.slot_id.in_(slot_ids),
                BookingAppointment.pending_slot_id.in_(slot_ids),
            ),
        )
    )
    by_slot: dict[UUID, BookingAppointment] = {}
    for appointment in rows:
        if appointment.slot_id in slot_ids:
            by_slot[appointment.slot_id] = appointment
        if (
            appointment.status is AppointmentStatus.RESCHEDULE_PENDING
            and appointment.pending_slot_id in slot_ids
        ):
            by_slot[appointment.pending_slot_id] = appointment
    return by_slot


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
    horizon_end = today + timedelta(days=max(settings.horizon_days, 1) - 1)
    slots = await free_slots(session, assistant_id, settings, today, horizon_end, now=moment)
    days: list[date] = []
    for slot in slots:
        day = slot.starts_at.astimezone(tz).date()
        if day in days:
            continue
        days.append(day)
        if len(days) >= limit:
            break
    return days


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
    """Создаёт заявку в статусе pending и занимает слот атомарно.

    `notify_admins=False` нужен боту: он сам отправляет карточку и знает её итог,
    чтобы не писать клиенту «Заявка отправлена», когда админам ничего не ушло.
    """
    moment = ensure_utc(now or utcnow())
    slot = await get_slot(session, assistant.id, slot_id)
    if slot.starts_at <= moment:
        raise slot_unavailable("Слот уже прошёл, выберите другое время")
    if not await _claim_slot(session, slot.id, SlotStatus.FREE, SlotStatus.PENDING):
        raise slot_unavailable()
    appointment = BookingAppointment(
        assistant_id=assistant.id,
        slot_id=slot.id,
        status=AppointmentStatus.PENDING,
        client_channel=channel,
        client_external_id=external_user_id,
        client_name=client_name,
        client_contact=client_contact,
        comment=comment,
    )
    session.add(appointment)
    await session.flush()
    await log_event(
        session,
        appointment,
        EventKind.CREATED,
        EventActor.CLIENT,
        payload={"slot_id": str(slot.id), "channel": str(channel)},
    )
    await session.commit()
    if notify_admins:
        await notify.notify_admins(session, assistant, appointment, kind="created", factory=factory)
    return appointment


async def confirm_appointment(
    session: AsyncSession,
    assistant: Assistant,
    appointment_id: UUID,
    *,
    actor: EventActor = EventActor.ADMIN,
    actor_user_id: UUID | None = None,
    factory: TelegramClientFactory | None = None,
) -> BookingAppointment:
    """Подтверждение заявки; у переноса старый слот освобождается, новый занимается."""
    appointment = await get_appointment(session, assistant.id, appointment_id)
    if appointment.status is AppointmentStatus.PENDING:
        if not await _claim_slot(session, appointment.slot_id, SlotStatus.PENDING, SlotStatus.BUSY):
            raise invalid_status()
        appointment.status = AppointmentStatus.CONFIRMED
        await log_event(
            session, appointment, EventKind.CONFIRMED, actor, actor_user_id=actor_user_id
        )
        text = "✅ Запись подтверждена. Ждём вас!"
    elif appointment.status is AppointmentStatus.RESCHEDULE_PENDING:
        new_slot_id = appointment.pending_slot_id
        if new_slot_id is None:
            raise invalid_status()
        if not await _claim_slot(session, new_slot_id, SlotStatus.PENDING, SlotStatus.BUSY):
            raise invalid_status("Новый слот переноса уже не занят этой заявкой")
        old_slot_id = appointment.slot_id
        await _free_slot(session, old_slot_id)
        appointment.slot_id = new_slot_id
        appointment.pending_slot_id = None
        appointment.status = AppointmentStatus.CONFIRMED
        await log_event(
            session,
            appointment,
            EventKind.RESCHEDULE_CONFIRMED,
            actor,
            actor_user_id=actor_user_id,
            payload={"from_slot_id": str(old_slot_id), "to_slot_id": str(new_slot_id)},
        )
        text = "✅ Перенос подтверждён: запись перенесена на новое время."
    else:
        raise invalid_status()
    appointment.admin_reminded_at = None
    await session.commit()
    # Вход в «Мои записи»: клиент сразу видит свои записи после решения админа.
    await notify.notify_client(
        session,
        assistant,
        appointment,
        text,
        factory=factory,
        reply_markup=notify.inline_markup(notify.records_button(), size=1),
    )
    return appointment


async def decline_appointment(
    session: AsyncSession,
    assistant: Assistant,
    appointment_id: UUID,
    *,
    reason: str | None = None,
    actor: EventActor = EventActor.ADMIN,
    actor_user_id: UUID | None = None,
    factory: TelegramClientFactory | None = None,
) -> BookingAppointment:
    """Отклонение заявки; у переноса запись остаётся на старом слоте."""
    declined_pending = False
    appointment = await get_appointment(session, assistant.id, appointment_id)
    if appointment.status is AppointmentStatus.PENDING:
        await _free_slot(session, appointment.slot_id)
        appointment.status = AppointmentStatus.DECLINED
        await log_event(
            session,
            appointment,
            EventKind.DECLINED,
            actor,
            actor_user_id=actor_user_id,
            payload={"reason": reason} if reason else None,
        )
        text = "К сожалению, заявка отклонена. Выберите другое время — мы будем рады видеть вас."
        declined_pending = True
    elif appointment.status is AppointmentStatus.RESCHEDULE_PENDING:
        new_slot_id = appointment.pending_slot_id
        await _free_slot(session, new_slot_id)
        appointment.pending_slot_id = None
        appointment.status = AppointmentStatus.CONFIRMED
        payload = {"slot_id": str(new_slot_id)}
        if reason:
            payload["reason"] = reason
        await log_event(
            session,
            appointment,
            EventKind.RESCHEDULE_DECLINED,
            actor,
            actor_user_id=actor_user_id,
            payload=payload,
        )
        text = "Перенос не согласован: запись остаётся на прежнем времени."
        declined_pending = False
    else:
        raise invalid_status()
    await session.commit()
    # После отказа предлагаем клиенту выбрать другое время кнопками дат.
    markup = (
        await other_times_markup(session, assistant.id)
        if declined_pending
        else notify.inline_markup(notify.records_button(), size=1)
    )
    await notify.notify_client(
        session, assistant, appointment, text, factory=factory, reply_markup=markup
    )
    return appointment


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
    """Отмена заявки: освобождаются оба слота, событие и уведомления по каналу."""
    old_slot_id = appointment.slot_id
    pending_slot_id = appointment.pending_slot_id
    await _free_slot(session, old_slot_id)
    await _free_slot(session, pending_slot_id)
    appointment.status = AppointmentStatus.CANCELLED
    appointment.pending_slot_id = None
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


async def request_reschedule(
    session: AsyncSession,
    assistant: Assistant,
    appointment_id: UUID,
    *,
    slot_id: UUID,
    channel: Channel,
    external_user_id: str,
    factory: TelegramClientFactory | None = None,
    notify_admins: bool = True,
) -> BookingAppointment:
    """Перенос от клиента: новый слот держится pending, старый — до решения админа."""
    appointment = await get_appointment(
        session,
        assistant.id,
        appointment_id,
        channel=channel,
        external_user_id=external_user_id,
    )
    if appointment.status not in (AppointmentStatus.PENDING, AppointmentStatus.CONFIRMED):
        raise invalid_status("Перенести можно только активную заявку")
    slot = await get_slot(session, assistant.id, slot_id)
    if slot.id == appointment.slot_id:
        raise slot_unavailable("Это то же время, выберите другое")
    if not await _claim_slot(session, slot.id, SlotStatus.FREE, SlotStatus.PENDING):
        raise slot_unavailable()
    appointment.pending_slot_id = slot.id
    appointment.status = AppointmentStatus.RESCHEDULE_PENDING
    await log_event(
        session,
        appointment,
        EventKind.RESCHEDULE_REQUESTED,
        EventActor.CLIENT,
        payload={"from_slot_id": str(appointment.slot_id), "to_slot_id": str(slot.id)},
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
    pending_slot: BookingSlot | None = None,
) -> AppointmentView:
    return AppointmentView(
        id=appointment.id,
        status=appointment.status,
        client_name=appointment.client_name,
        client_contact=appointment.client_contact,
        client_channel=appointment.client_channel,
        slot=SlotRef(id=slot.id, starts_at=slot.starts_at, ends_at=slot.ends_at),
        pending_slot=(
            SlotRef(
                id=pending_slot.id,
                starts_at=pending_slot.starts_at,
                ends_at=pending_slot.ends_at,
            )
            if pending_slot is not None
            else None
        ),
        comment=appointment.comment,
        created_at=appointment.created_at,
        updated_at=appointment.updated_at,
    )


async def appointment_views(
    session: AsyncSession, appointments: list[BookingAppointment]
) -> list[AppointmentView]:
    """Заявки со слотами: слоты читаются одним запросом на список."""
    slot_ids = {appointment.slot_id for appointment in appointments}
    slot_ids.update(
        appointment.pending_slot_id
        for appointment in appointments
        if appointment.pending_slot_id is not None
    )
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
        pending = slots.get(appointment.pending_slot_id) if appointment.pending_slot_id else None
        views.append(appointment_view(appointment, slot, pending))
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
    session: AsyncSession, appointments: list[BookingAppointment]
) -> list[PublicAppointment]:
    """Заявки для публичного API вместе с журналом событий."""
    views = await appointment_views(session, appointments)
    events = await event_views_map(session, [view.id for view in views])
    return [
        PublicAppointment(**view.model_dump(), events=events.get(view.id, [])) for view in views
    ]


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
