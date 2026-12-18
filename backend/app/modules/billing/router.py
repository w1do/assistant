"""HTTP-эндпоинты биллинга для панели аккаунта."""

from typing import Annotated

from fastapi import APIRouter, Depends

from app.core.config import get_settings
from app.core.rbac import SessionDep, WorkspaceMember, WorkspaceOwner
from app.modules.billing import repository, service
from app.modules.billing.models import BalanceTransaction
from app.modules.billing.schemas import (
    BalanceTransactionRead,
    PromoActivationRequest,
    WorkspaceBillingRead,
)
from app.shared.pagination import Page, PageParams, page_params, paginate
from app.shared.responses import ErrorResponse

router = APIRouter(prefix="/api/v1/workspaces", tags=["billing"])


@router.get("/{workspace_id}/billing", response_model=WorkspaceBillingRead)
async def get_billing(access: WorkspaceMember, session: SessionDep) -> WorkspaceBillingRead:
    return await service.workspace_billing(session, access.workspace, get_settings())


@router.get(
    "/{workspace_id}/billing/transactions",
    response_model=list[BalanceTransactionRead],
)
async def get_transactions(
    access: WorkspaceMember,
    session: SessionDep,
    params: Annotated[PageParams, Depends(page_params)],
) -> list[BalanceTransactionRead]:
    page: Page[BalanceTransaction] = await paginate(
        session, repository.transactions_stmt(access.workspace.id), params
    )
    return [BalanceTransactionRead.model_validate(item) for item in page.items]


@router.post(
    "/{workspace_id}/billing/promo-code",
    response_model=WorkspaceBillingRead,
    responses={
        400: {
            "model": ErrorResponse,
            "description": "Промокод недействителен, истёк, исчерпан или уже использован",
        },
    },
)
async def activate_promo_code(
    payload: PromoActivationRequest,
    access: WorkspaceOwner,
    session: SessionDep,
) -> WorkspaceBillingRead:
    await service.activate_discount(session, access.workspace, payload.code)
    await session.commit()
    return await service.workspace_billing(session, access.workspace, get_settings())
