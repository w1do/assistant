"""Фоновые задачи модуля «Записи»: напоминания, истечение оплаты и сетка.

Все задачи идемпотентны: напоминание помечается отметкой в заявке, истечение
оплаты и автоосвобождение идут условным `UPDATE` со статусом в `WHERE`, сетка
дозаполняется по ключу (assistant_id, starts_at). Ошибки Telegram гасит `notify`,
задача не падает.
"""

import logging
from datetime import timedelta

from sqlalchemy import select, update

from app.modules.assistants.models import Assistant
from app.shared.time import utcnow

from . import notify, service
from .models import (
    AppointmentStatus,
    BookingAppointment,
    BookingSlot,
    EventActor,
    EventKind,
    SlotStatus,
)

logger = logging.getLogger(__name__)

CLIENT_REMINDER_TEXT = (
    "⏰ Напоминаем о записи: {moment} ({timezone}). "
    "Если планы изменились, отмените запись или запросите перенос."
)
PAYMENT_EXPIRED_TEXT = "Время на оплату вышло, слот освобождён. Записаться снова — /записаться."


async def send_reminders(ctx: dict) -> None:
    """Каждые 5 минут: напоминание клиенту о боевой записи."""
    deps = ctx["deps"]
    async with deps.session_factory() as session:
        # Модуль выключили у ассистента — новые напоминания по его заявкам не нужны.
        enabled = set(await service.enabled_assistant_ids(session))
        await _remind_clients(session, deps.telegram_factory, enabled)


async def expire_unpaid(ctx: dict) -> None:
    """Каждую минуту: неоплаченная запись истекает, слот освобождается."""
    deps = ctx["deps"]
    async with deps.session_factory() as session:
        enabled = set(await service.enabled_assistant_ids(session))
        if not enabled:
            return
        expired = await _expire_unpaid(session, deps.telegram_factory, enabled)
    if expired:
        logger.info("Записи: освобождено неоплаченных слотов — %d", expired)


async def release_finished_slots(ctx: dict) -> None:
    """Каждые 5 минут: завершившиеся слоты освобождаются, заявки становятся completed."""
    deps = ctx["deps"]
    async with deps.session_factory() as session:
        enabled = set(await service.enabled_assistant_ids(session))
        if not enabled:
            return
        targets = [
            assistant_id
            for assistant_id in enabled
            if (await service.load_settings(session, assistant_id)).auto_release_enabled
        ]
        released = await _release_finished(session, set(targets))
    if released:
        logger.info("Записи: автоосвобождено слотов — %d", released)


async def refill_grid(ctx: dict) -> None:
    """Раз в сутки: дозаполнение сетки у всех ассистентов с включённым модулем."""
    deps = ctx["deps"]
    async with deps.session_factory() as session:
        for assistant_id in await service.enabled_assistant_ids(session):
            settings = await service.load_settings(session, assistant_id)
            await service.regenerate_grid(session, assistant_id, settings)


async def _expire_unpaid(session, factory, enabled: set) -> int:
    """Заявки, у которых срок оплаты прошёл: expired, слот free, клиенту текст.

    Ручной разбор сомнительного чека (`receipt_review`) ограничен тем же сроком:
    запись остаётся `awaiting_payment`, поэтому истечение снимает её и освобождает
    слот, как и любую неоплаченную. Держать слот бесконечно нельзя.
    """
    now = utcnow()
    rows = list(
        await session.scalars(
            select(BookingAppointment).where(
                BookingAppointment.status == AppointmentStatus.AWAITING_PAYMENT,
                BookingAppointment.payment_deadline.is_not(None),
                BookingAppointment.payment_deadline < now,
            )
        )
    )
    expired = 0
    for appointment in rows:
        if appointment.assistant_id not in enabled:
            continue
        assistant = await session.get(Assistant, appointment.assistant_id)
        if assistant is None:
            continue
        # Условный переход: второй проход по той же заявке ничего не меняет.
        if not await service.expire_appointment(session, appointment, now=now):
            continue
        expired += 1
        await notify.notify_client(
            session, assistant, appointment, PAYMENT_EXPIRED_TEXT, factory=factory
        )
        await notify.notify_admins(session, assistant, appointment, kind="expired", factory=factory)
    return expired


async def _remind_clients(session, factory, enabled: set) -> None:
    """Напоминание клиенту перед записью: один раз."""
    now = utcnow()
    rows = await session.execute(
        select(BookingAppointment, BookingSlot)
        .join(BookingSlot, BookingSlot.id == BookingAppointment.slot_id)
        .where(
            BookingAppointment.status == AppointmentStatus.BOOKED,
            BookingAppointment.client_reminded_at.is_(None),
            BookingSlot.starts_at > now,
        )
    )
    for appointment, slot in rows.all():
        if appointment.assistant_id not in enabled:
            continue
        settings = await service.load_settings(session, appointment.assistant_id)
        if not settings.client_reminder_enabled:
            continue
        if slot.starts_at > now + timedelta(hours=settings.client_reminder_hours):
            continue
        assistant = await session.get(Assistant, appointment.assistant_id)
        if assistant is None:
            continue
        claimed = await session.execute(
            update(BookingAppointment)
            .where(
                BookingAppointment.id == appointment.id,
                BookingAppointment.client_reminded_at.is_(None),
            )
            .values(client_reminded_at=now)
        )
        if claimed.rowcount != 1:
            continue
        appointment.client_reminded_at = now
        await service.log_event(session, appointment, EventKind.REMINDER_CLIENT, EventActor.SYSTEM)
        await session.commit()
        tz = await notify.timezone_for(session, assistant.id)
        await notify.notify_client(
            session,
            assistant,
            appointment,
            CLIENT_REMINDER_TEXT.format(
                moment=notify.format_moment(slot.starts_at, tz), timezone=tz.key
            ),
            factory=factory,
        )


async def _release_finished(session, assistant_ids: set) -> int:
    """Опустевшие слоты: busy с прошедшим временем окончания → free.

    Закрытые вручную слоты (`closed`) не трогаем никогда, а слоты, которые держат
    заявки `awaiting_payment` или `booked`, ждут своей очереди: истечение оплаты
    считает отдельная задача.
    """
    if not assistant_ids:
        return 0
    now = utcnow()
    slots = list(
        await session.scalars(
            select(BookingSlot).where(
                BookingSlot.assistant_id.in_(assistant_ids),
                BookingSlot.status == SlotStatus.BUSY,
                BookingSlot.ends_at <= now,
            )
        )
    )
    released = 0
    for slot in slots:
        holding = await service.occupying_appointments(session, slot.assistant_id, [slot.id])
        appointment = holding.get(slot.id)
        if appointment is not None and appointment.status is not AppointmentStatus.BOOKED:
            continue
        claimed = await session.execute(
            update(BookingSlot)
            .where(BookingSlot.id == slot.id, BookingSlot.status == SlotStatus.BUSY)
            .values(status=SlotStatus.FREE, updated_at=now)
        )
        if claimed.rowcount != 1:
            continue
        released += 1
        if appointment is not None:
            completed = await session.execute(
                update(BookingAppointment)
                .where(
                    BookingAppointment.id == appointment.id,
                    BookingAppointment.status == AppointmentStatus.BOOKED,
                )
                .values(status=AppointmentStatus.COMPLETED)
            )
            if completed.rowcount == 1:
                await service.log_event(
                    session, appointment, EventKind.COMPLETED, EventActor.SYSTEM
                )
        await session.commit()
    return released
