"""HTTP-эндпоинты заявок ассистента: список, карточка, повтор отправки и статус."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from app.core.rbac import SessionDep, WorkspaceAdmin, WorkspaceMember
from app.modules.assistants.service import get_assistant_or_404
from app.modules.leads import repository, service
from app.modules.leads.actions.resend_lead_action import ResendLeadAction
from app.modules.leads.actions.update_lead_status_action import UpdateLeadStatusAction
from app.modules.leads.schemas import LeadRead, LeadStatusUpdate
from app.modules.telegram.deps import TelegramClientFactory, get_telegram_client_factory
from app.shared.enums import LeadDeliveryStatus, LeadStatus
from app.shared.pagination import PageParams, page_params, paginate

router = APIRouter(prefix="/api/v1/workspaces", tags=["leads"])

TelegramFactoryDep = Annotated[TelegramClientFactory, Depends(get_telegram_client_factory)]
PageDep = Annotated[PageParams, Depends(page_params)]


@router.get(
    "/{workspace_id}/assistants/{assistant_id}/leads",
    response_model=list[LeadRead],
)
async def list_leads(
    access: WorkspaceMember,
    session: SessionDep,
    assistant_id: UUID,
    params: PageDep,
    status: Annotated[LeadStatus | None, Query()] = None,
    delivery_status: Annotated[LeadDeliveryStatus | None, Query()] = None,
) -> list[LeadRead]:
    """Заявки ассистента, новые первыми, с отбором по статусу и итогу доставки."""
    assistant = await get_assistant_or_404(
        session, workspace_id=access.workspace.id, assistant_id=assistant_id
    )
    page = await paginate(
        session,
        repository.leads_stmt(assistant.id, status=status, delivery_status=delivery_status),
        params,
        converter=LeadRead,
    )
    return list(page.items)


@router.get(
    "/{workspace_id}/assistants/{assistant_id}/leads/{lead_id}",
    response_model=LeadRead,
)
async def get_lead(
    access: WorkspaceMember,
    session: SessionDep,
    assistant_id: UUID,
    lead_id: UUID,
) -> LeadRead:
    await get_assistant_or_404(session, workspace_id=access.workspace.id, assistant_id=assistant_id)
    lead = await service.get_lead_or_404(session, assistant_id=assistant_id, lead_id=lead_id)
    return LeadRead.model_validate(lead)


@router.post(
    "/{workspace_id}/assistants/{assistant_id}/leads/{lead_id}/resend",
    response_model=LeadRead,
)
async def resend_lead(
    access: WorkspaceAdmin,
    session: SessionDep,
    telegram_factory: TelegramFactoryDep,
    assistant_id: UUID,
    lead_id: UUID,
) -> LeadRead:
    """Повторная отправка карточки всем администраторам и обновление `delivery_*`."""
    assistant = await get_assistant_or_404(
        session, workspace_id=access.workspace.id, assistant_id=assistant_id
    )
    lead = await service.get_lead_or_404(session, assistant_id=assistant.id, lead_id=lead_id)
    await ResendLeadAction(session, factory=telegram_factory).handle(assistant=assistant, lead=lead)
    return LeadRead.model_validate(lead)


@router.patch(
    "/{workspace_id}/assistants/{assistant_id}/leads/{lead_id}",
    response_model=LeadRead,
)
async def update_lead(
    payload: LeadStatusUpdate,
    access: WorkspaceAdmin,
    session: SessionDep,
    assistant_id: UUID,
    lead_id: UUID,
) -> LeadRead:
    """Статус из панели: `new` — ждёт обработки, `done` — обработана."""
    await get_assistant_or_404(session, workspace_id=access.workspace.id, assistant_id=assistant_id)
    lead = await service.get_lead_or_404(session, assistant_id=assistant_id, lead_id=lead_id)
    await UpdateLeadStatusAction(session).handle(lead=lead, status=payload.status)
    return LeadRead.model_validate(lead)
