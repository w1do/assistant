"""Публичный API модуля «Записи».

Монтируется в `/api/v1/public/modules/booking/...` и авторизуется ключом
ассистента (`ApiIdentityDep`): ключ #33 выдаётся конкретному ассистенту, поэтому
заявки и слоты всегда принадлежат ему. Чужая заявка неотличима от несуществующей.
Чек об оплате приходит тем же путём, что в боте: файл проверяет тот же разбор.
"""

import hashlib
from datetime import date
from uuid import UUID

from fastapi import APIRouter, Depends, File, Query, UploadFile

from app.core.errors import ValidationFailedError
from app.core.rbac import SessionDep
from app.modules.public_api.keys import ApiIdentityDep, api_key_rate_limit
from app.shared.enums import Channel

from . import receipt, service
from .models import EventActor
from .schemas import (
    MAX_RANGE_DAYS,
    MAX_RECEIPT_BYTES,
    RECEIPT_IMAGE_TYPES,
    RECEIPT_PDF_TYPE,
    AppointmentCancel,
    AppointmentCreate,
    AppointmentReschedule,
    PublicAppointment,
    PublicAppointmentList,
    PublicSlot,
    PublicSlotRange,
    ReceiptResult,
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


@router.get(
    "/slots",
    response_model=PublicSlotRange,
    dependencies=[Depends(api_key_rate_limit("module_booking_slots"))],
)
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


@router.post(
    "/appointments",
    response_model=PublicAppointment,
    dependencies=[Depends(api_key_rate_limit("module_booking_appointment_create"))],
)
async def create_appointment(
    payload: AppointmentCreate, identity: ApiIdentityDep, session: SessionDep
) -> PublicAppointment:
    """Заявка: с предоплатой ждёт оплаты и отдаёт реквизиты, без неё сразу записана."""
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
    settings = await service.load_settings(session, identity.assistant.id)
    return (await service.public_appointment_views(session, [appointment], settings=settings))[0]


@router.get(
    "/appointments",
    response_model=PublicAppointmentList,
    dependencies=[Depends(api_key_rate_limit("module_booking_appointment_list"))],
)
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


@router.post(
    "/appointments/{appointment_id}/cancel",
    response_model=PublicAppointment,
    dependencies=[Depends(api_key_rate_limit("module_booking_appointment_cancel"))],
)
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
    settings = await service.load_settings(session, identity.assistant.id)
    return (await service.public_appointment_views(session, [appointment], settings=settings))[0]


@router.post(
    "/appointments/{appointment_id}/reschedule",
    response_model=PublicAppointment,
    dependencies=[Depends(api_key_rate_limit("module_booking_appointment_reschedule"))],
)
async def reschedule_appointment(
    appointment_id: UUID,
    payload: AppointmentReschedule,
    identity: ApiIdentityDep,
    session: SessionDep,
) -> PublicAppointment:
    """Перенос клиентом: сразу на выбранный свободный слот, без чьего-либо решения."""
    appointment = await service.reschedule_appointment(
        session,
        identity.assistant,
        appointment_id,
        slot_id=payload.slot_id,
        channel=payload.channel,
        external_user_id=payload.external_user_id,
    )
    settings = await service.load_settings(session, identity.assistant.id)
    return (await service.public_appointment_views(session, [appointment], settings=settings))[0]


@router.post(
    "/appointments/{appointment_id}/receipt",
    response_model=ReceiptResult,
    dependencies=[Depends(api_key_rate_limit("module_booking_appointment_receipt"))],
)
async def upload_receipt(
    appointment_id: UUID,
    identity: ApiIdentityDep,
    session: SessionDep,
    file: UploadFile = File(description="Чек об оплате: картинка или PDF, до 10 МБ"),
) -> ReceiptResult:
    """Чек об оплате: тот же разбор, что в боте, — вердикт и причина в ответе."""
    data = await file.read(MAX_RECEIPT_BYTES + 1)
    if len(data) > MAX_RECEIPT_BYTES:
        raise ValidationFailedError("Файл больше 10 МБ — пришлите чек поменьше")
    mime_type = (file.content_type or "").split(";")[0].strip().lower()
    if mime_type != RECEIPT_PDF_TYPE and mime_type not in RECEIPT_IMAGE_TYPES:
        raise ValidationFailedError("Пришлите чек картинкой (JPEG, PNG, WebP) или PDF")
    appointment = await service.get_appointment(session, identity.assistant.id, appointment_id)
    outcome = await service.submit_receipt(
        session,
        identity.assistant,
        appointment.id,
        chat=receipt.chat_model_for(identity.workspace),
        data=data,
        mime_type=mime_type,
        # У загруженного файла нет Telegram-идентификатора: антидубль по содержимому.
        file_unique_id=hashlib.sha256(data).hexdigest(),
    )
    settings = await service.load_settings(session, identity.assistant.id)
    views = await service.public_appointment_views(
        session, [outcome.appointment], settings=settings
    )
    return ReceiptResult(verdict=outcome.verdict, reason=outcome.reason, appointment=views[0])
