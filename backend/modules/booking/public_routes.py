"""Публичный API модуля «Записи».

Монтируется в `/api/v1/public/modules/booking/...` и авторизуется ключом
ассистента (`ApiIdentityDep`): ключ #33 выдаётся конкретному ассистенту, поэтому
заявки и слоты всегда принадлежат ему. Чужая заявка неотличима от несуществующей.
"""

from datetime import date
from uuid import UUID

from fastapi import APIRouter, Query

from app.core.errors import ValidationFailedError
from app.core.rbac import SessionDep
from app.modules.public_api.keys import ApiIdentityDep
from app.shared.enums import Channel

from . import service
from .models import EventActor
from .schemas import (
    MAX_RANGE_DAYS,
    AppointmentCancel,
    AppointmentCreate,
    AppointmentReschedule,
    PublicAppointment,
    PublicAppointmentList,
    PublicSlot,
    PublicSlotRange,
)

router = APIRouter(tags=["modules"])


def _channel(value: str) -> Channel:
    try:
        return Channel(value)
    except ValueError:
        raise ValidationFailedError(f"Неизвестный канал «{value}»") from None


def _check_range(date_from: date, date_to: date) -> None:
    if date_to < date_from:
        raise ValidationFailedError("date_to не может быть раньше date_from")
    if (date_to - date_from).days + 1 > MAX_RANGE_DAYS:
        raise ValidationFailedError(f"Период не может быть длиннее {MAX_RANGE_DAYS} дней")


@router.get("/slots", response_model=PublicSlotRange)
async def read_slots(
    identity: ApiIdentityDep,
    session: SessionDep,
    date_from: date = Query(description="Первый день периода в таймзоне ассистента"),
    date_to: date = Query(description="Последний день периода включительно"),
) -> PublicSlotRange:
    """Свободные слоты на будущее: только время, без данных заявок."""
    _check_range(date_from, date_to)
    settings = await service.load_settings(session, identity.assistant.id)
    slots = await service.free_slots(session, identity.assistant.id, settings, date_from, date_to)
    return PublicSlotRange(
        timezone=settings.timezone,
        items=[
            PublicSlot(id=slot.id, starts_at=slot.starts_at, ends_at=slot.ends_at) for slot in slots
        ],
    )


@router.post("/appointments", response_model=PublicAppointment)
async def create_appointment(
    payload: AppointmentCreate, identity: ApiIdentityDep, session: SessionDep
) -> PublicAppointment:
    """Заявка в статусе pending: слот занимается атомарно, карточка уходит админам."""
    appointment = await service.create_appointment(
        session,
        identity.assistant,
        slot_id=payload.slot_id,
        channel=payload.channel,
        external_user_id=payload.external_user_id,
        client_name=payload.client_name,
        client_contact=payload.client_contact,
        comment=payload.comment,
    )
    return (await service.public_appointment_views(session, [appointment]))[0]


@router.get("/appointments", response_model=PublicAppointmentList)
async def read_appointments(
    identity: ApiIdentityDep,
    session: SessionDep,
    channel: str = Query(description="Канал клиента: telegram, api, avito, max"),
    external_user_id: str = Query(description="Идентификатор клиента в этом канале"),
) -> PublicAppointmentList:
    """Заявки одного клиента: только его пара канал + внешний ID."""
    client_channel = _channel(channel)
    settings = await service.load_settings(session, identity.assistant.id)
    return PublicAppointmentList(
        items=await service.list_appointments(
            session,
            identity.assistant.id,
            settings,
            channel=client_channel,
            external_user_id=external_user_id,
        )
    )


@router.post("/appointments/{appointment_id}/cancel", response_model=PublicAppointment)
async def cancel_appointment(
    appointment_id: UUID,
    payload: AppointmentCancel,
    identity: ApiIdentityDep,
    session: SessionDep,
) -> PublicAppointment:
    """Отмена клиентом: слот освобождается сразу и доступен для новой записи."""
    appointment = await service.cancel_appointment(
        session,
        identity.assistant,
        appointment_id,
        actor=EventActor.CLIENT,
        channel=payload.channel,
        external_user_id=payload.external_user_id,
    )
    return (await service.public_appointment_views(session, [appointment]))[0]


@router.post("/appointments/{appointment_id}/reschedule", response_model=PublicAppointment)
async def reschedule_appointment(
    appointment_id: UUID,
    payload: AppointmentReschedule,
    identity: ApiIdentityDep,
    session: SessionDep,
) -> PublicAppointment:
    """Перенос от клиента: новый слот резервируется pending до решения админа."""
    appointment = await service.request_reschedule(
        session,
        identity.assistant,
        appointment_id,
        slot_id=payload.slot_id,
        channel=payload.channel,
        external_user_id=payload.external_user_id,
    )
    return (await service.public_appointment_views(session, [appointment]))[0]
