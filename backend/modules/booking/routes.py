"""Маршруты панели модуля «Записи».

Монтируются в карточку ассистента: `/assistants/{assistant_id}/modules/booking/...`.
Чтение доступно участнику проекта, изменения — владельцу и админам (оператор
видит календарь, но не правит расписание и не решает по заявкам).
"""

from datetime import date
from uuid import UUID

from fastapi import APIRouter, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ValidationFailedError
from app.core.rbac import SessionDep, WorkspaceAdmin, WorkspaceMember
from app.modules.assistants.models import Assistant
from app.modules.assistants.service import get_assistant_or_404

from . import service
from .models import AppointmentStatus, EventActor
from .schemas import (
    MAX_RANGE_DAYS,
    AppointmentDetail,
    AppointmentList,
    AppointmentView,
    DecisionPayload,
    Settings,
    SlotCreate,
    SlotRange,
    SlotView,
)

router = APIRouter(tags=["modules"])


async def _assistant(
    session: AsyncSession, access: WorkspaceMember, assistant_id: UUID
) -> Assistant:
    return await get_assistant_or_404(
        session, workspace_id=access.workspace.id, assistant_id=assistant_id
    )


def _check_range(date_from: date, date_to: date) -> None:
    """Период включительно и не длиннее MAX_RANGE_DAYS."""
    if date_to < date_from:
        raise ValidationFailedError("date_to не может быть раньше date_from")
    if (date_to - date_from).days + 1 > MAX_RANGE_DAYS:
        raise ValidationFailedError(f"Период не может быть длиннее {MAX_RANGE_DAYS} дней")


@router.get("/settings", response_model=Settings)
async def read_settings(
    assistant_id: UUID, access: WorkspaceMember, session: SessionDep
) -> Settings:
    """Расписание ассистента; без сохранённых настроек — значения по умолчанию."""
    assistant = await _assistant(session, access, assistant_id)
    return await service.load_settings(session, assistant.id)


@router.put("/settings", response_model=Settings)
async def update_settings(
    assistant_id: UUID, payload: Settings, access: WorkspaceAdmin, session: SessionDep
) -> Settings:
    """Сохраняет расписание и сразу дозаполняет сетку на горизонт."""
    assistant = await _assistant(session, access, assistant_id)
    saved = await service.save_settings(session, assistant.id, payload)
    await service.regenerate_grid(session, assistant.id, saved)
    return saved


@router.get("/slots", response_model=SlotRange)
async def read_slots(
    assistant_id: UUID,
    access: WorkspaceMember,
    session: SessionDep,
    date_from: date = Query(description="Первый день периода в таймзоне ассистента"),
    date_to: date = Query(description="Последний день периода включительно"),
) -> SlotRange:
    """Слоты периода с занимающими их заявками."""
    assistant = await _assistant(session, access, assistant_id)
    _check_range(date_from, date_to)
    settings = await service.load_settings(session, assistant.id)
    return SlotRange(
        timezone=settings.timezone,
        items=await service.list_slots(session, assistant.id, settings, date_from, date_to),
    )


@router.post("/slots", response_model=SlotView)
async def create_slot(
    assistant_id: UUID, payload: SlotCreate, access: WorkspaceAdmin, session: SessionDep
) -> SlotView:
    """Ручной слот вне сетки; пересечение с существующим слотом — 409."""
    assistant = await _assistant(session, access, assistant_id)
    settings = await service.load_settings(session, assistant.id)
    slot = await service.create_manual_slot(
        session, assistant.id, settings, payload.starts_at, payload.ends_at
    )
    return SlotView(
        id=slot.id,
        starts_at=slot.starts_at,
        ends_at=slot.ends_at,
        status=slot.status,
        source=slot.source,
    )


@router.post("/slots/{slot_id}/close", response_model=SlotView)
async def close_slot(
    assistant_id: UUID, slot_id: UUID, access: WorkspaceAdmin, session: SessionDep
) -> SlotView:
    """Закрывает свободный слот: записаться на него нельзя."""
    assistant = await _assistant(session, access, assistant_id)
    slot = await service.close_slot(session, assistant.id, slot_id)
    return SlotView(
        id=slot.id,
        starts_at=slot.starts_at,
        ends_at=slot.ends_at,
        status=slot.status,
        source=slot.source,
    )


@router.post("/slots/{slot_id}/release", response_model=SlotView)
async def release_slot(
    assistant_id: UUID, slot_id: UUID, access: WorkspaceAdmin, session: SessionDep
) -> SlotView:
    """Освобождает слот: активная заявка отменяется с событием released."""
    assistant = await _assistant(session, access, assistant_id)
    slot = await service.release_slot(session, assistant, slot_id, actor_user_id=access.user.id)
    return SlotView(
        id=slot.id,
        starts_at=slot.starts_at,
        ends_at=slot.ends_at,
        status=slot.status,
        source=slot.source,
    )


@router.get("/appointments", response_model=AppointmentList)
async def read_appointments(
    assistant_id: UUID,
    access: WorkspaceMember,
    session: SessionDep,
    status: AppointmentStatus | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
) -> AppointmentList:
    """Заявки ассистента с фильтрами по статусу и периоду слотов."""
    assistant = await _assistant(session, access, assistant_id)
    if date_from is not None and date_to is not None:
        _check_range(date_from, date_to)
    settings = await service.load_settings(session, assistant.id)
    return AppointmentList(
        items=await service.list_appointments(
            session,
            assistant.id,
            settings,
            status=status,
            date_from=date_from,
            date_to=date_to,
        )
    )


@router.get("/appointments/{appointment_id}", response_model=AppointmentDetail)
async def read_appointment(
    assistant_id: UUID,
    appointment_id: UUID,
    access: WorkspaceMember,
    session: SessionDep,
) -> AppointmentDetail:
    """Заявка с журналом событий: кто и когда менял её статус."""
    assistant = await _assistant(session, access, assistant_id)
    appointment = await service.get_appointment(session, assistant.id, appointment_id)
    views = await service.appointment_views(session, [appointment])
    base = views[0]
    return AppointmentDetail(
        **base.model_dump(),
        events=await service.appointment_events(session, appointment.id),
    )


@router.post("/appointments/{appointment_id}/confirm", response_model=AppointmentView)
async def confirm_appointment(
    assistant_id: UUID,
    appointment_id: UUID,
    access: WorkspaceAdmin,
    session: SessionDep,
) -> AppointmentView:
    """Подтверждает заявку или запрошенный перенос."""
    assistant = await _assistant(session, access, assistant_id)
    appointment = await service.confirm_appointment(
        session, assistant, appointment_id, actor_user_id=access.user.id
    )
    return (await service.appointment_views(session, [appointment]))[0]


@router.post("/appointments/{appointment_id}/decline", response_model=AppointmentView)
async def decline_appointment(
    assistant_id: UUID,
    appointment_id: UUID,
    access: WorkspaceAdmin,
    session: SessionDep,
    payload: DecisionPayload | None = None,
) -> AppointmentView:
    """Отклоняет заявку: слот освобождается, перенос остаётся на старом времени."""
    assistant = await _assistant(session, access, assistant_id)
    appointment = await service.decline_appointment(
        session,
        assistant,
        appointment_id,
        reason=payload.reason if payload is not None else None,
        actor_user_id=access.user.id,
    )
    return (await service.appointment_views(session, [appointment]))[0]


@router.post("/appointments/{appointment_id}/cancel", response_model=AppointmentView)
async def cancel_appointment(
    assistant_id: UUID,
    appointment_id: UUID,
    access: WorkspaceAdmin,
    session: SessionDep,
    payload: DecisionPayload | None = None,
) -> AppointmentView:
    """Отменяет заявку админом: оба слота переноса освобождаются."""
    assistant = await _assistant(session, access, assistant_id)
    appointment = await service.cancel_appointment(
        session,
        assistant,
        appointment_id,
        reason=payload.reason if payload is not None else None,
        actor=EventActor.ADMIN,
        actor_user_id=access.user.id,
    )
    return (await service.appointment_views(session, [appointment]))[0]
