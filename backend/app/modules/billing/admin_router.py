"""Админ-API супер-администратора: цена запроса, промокоды, баланс аккаунтов."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Response, status
from sqlalchemy import select

from app.core.errors import ConflictError, NotFoundError
from app.core.rbac import SessionDep, SuperAdmin
from app.modules.audit.service import record_audit
from app.modules.billing import repository, service
from app.modules.billing.models import PromoCode
from app.modules.billing.schemas import (
    AdminAccountRead,
    BalanceTopUpRead,
    BalanceTopUpRequest,
    BillingSettingsRead,
    BillingSettingsUpdate,
    PromoCodeCreate,
    PromoCodeRead,
    PromoCodeUpdate,
)
from app.modules.workspaces.models import Workspace
from app.shared.pagination import Page, PageParams, page_params, paginate
from app.shared.responses import ErrorResponse

router = APIRouter(prefix="/api/v1/admin", tags=["admin"])


@router.get("/billing/settings", response_model=BillingSettingsRead)
async def get_billing_settings(session: SessionDep, admin: SuperAdmin) -> BillingSettingsRead:
    setting = await repository.get_billing_setting(session)
    if setting is None:
        return BillingSettingsRead(request_price_minor=await service.request_price_minor(session))
    return BillingSettingsRead(
        request_price_minor=setting.request_price_minor,
        updated_at=setting.updated_at,
    )


@router.put("/billing/settings", response_model=BillingSettingsRead)
async def update_billing_settings(
    payload: BillingSettingsUpdate,
    session: SessionDep,
    admin: SuperAdmin,
) -> BillingSettingsRead:
    setting = await service.set_request_price_minor(session, payload.request_price_minor)
    record_audit(
        session,
        actor=admin,
        workspace_id=None,
        action="billing.request_price_updated",
        target_type="billing_settings",
        target_id=None,
        details={"request_price_minor": setting.request_price_minor},
    )
    await session.commit()
    return BillingSettingsRead(
        request_price_minor=setting.request_price_minor,
        updated_at=setting.updated_at,
    )


@router.get("/accounts", response_model=list[AdminAccountRead])
async def get_accounts(
    session: SessionDep,
    admin: SuperAdmin,
    params: Annotated[PageParams, Depends(page_params)],
    search: Annotated[str | None, Query(max_length=255)] = None,
) -> list[AdminAccountRead]:
    accounts = await repository.list_accounts(session, params, search)
    return [
        AdminAccountRead(
            workspace_id=workspace.id,
            name=workspace.name,
            slug=workspace.slug,
            owner_email=email,
            balance_minor=service.balance_minor(workspace),
            created_at=workspace.created_at,
        )
        for workspace, email in accounts
    ]


@router.post(
    "/accounts/{workspace_id}/balance",
    response_model=BalanceTopUpRead,
    responses={
        400: {"model": ErrorResponse, "description": "Некорректная сумма или промокод"},
        409: {
            "model": ErrorResponse,
            "description": "Idempotency-Key уже использован для другого аккаунта",
        },
    },
)
async def top_up_balance(
    payload: BalanceTopUpRequest,
    workspace_id: UUID,
    session: SessionDep,
    admin: SuperAdmin,
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key", max_length=128)] = None,
) -> BalanceTopUpRead:
    """Пополнение баланса; повтор с тем же `Idempotency-Key` не зачисляет сумму второй раз."""
    workspace = await session.get(Workspace, workspace_id)
    if workspace is None:
        raise NotFoundError("Workspace не найден")
    balance_before = workspace.balance_minor
    result = await service.top_up(
        session,
        workspace,
        amount_minor=payload.amount_minor,
        promo_code=payload.promo_code,
        comment=payload.comment,
        created_by=admin,
        idempotency_key=idempotency_key,
    )
    if workspace.balance_minor != balance_before:
        record_audit(
            session,
            actor=admin,
            workspace_id=workspace.id,
            action="billing.balance_topped_up",
            target_type="workspace",
            target_id=str(workspace.id),
            details={
                "amount_minor": payload.amount_minor,
                "credited_minor": result.credited_minor,
                "bonus_minor": result.bonus_minor,
                "promo_code": result.promo_code.code if result.promo_code is not None else None,
            },
        )
    await session.commit()
    return BalanceTopUpRead(
        workspace_id=workspace.id,
        balance_minor=result.balance_minor,
        credited_minor=result.credited_minor,
        bonus_minor=result.bonus_minor,
        promo_code=result.promo_code.code if result.promo_code is not None else None,
    )


@router.get("/promo-codes", response_model=list[PromoCodeRead])
async def get_promo_codes(
    session: SessionDep,
    admin: SuperAdmin,
    params: Annotated[PageParams, Depends(page_params)],
) -> list[PromoCodeRead]:
    page: Page[PromoCode] = await paginate(session, repository.promo_codes_stmt(), params)
    return [PromoCodeRead.model_validate(promo) for promo in page.items]


@router.post(
    "/promo-codes",
    response_model=PromoCodeRead,
    status_code=status.HTTP_201_CREATED,
    responses={
        409: {"model": ErrorResponse, "description": "Промокод с таким кодом уже существует"},
    },
)
async def create_promo_code(
    payload: PromoCodeCreate,
    session: SessionDep,
    admin: SuperAdmin,
) -> PromoCodeRead:
    existing = await repository.get_promo_code(session, code=payload.code)
    if existing is not None:
        raise ConflictError("Промокод с таким кодом уже существует")
    promo = PromoCode(
        code=payload.code,
        kind=payload.kind,
        percent=payload.percent,
        discount_days=payload.discount_days,
        expires_at=payload.expires_at,
        max_redemptions=payload.max_redemptions,
        is_active=payload.is_active,
        created_by_id=admin.id,
    )
    session.add(promo)
    await session.flush()
    record_audit(
        session,
        actor=admin,
        workspace_id=None,
        action="billing.promo_created",
        target_type="promo_code",
        target_id=str(promo.id),
        details={
            "code": promo.code,
            "kind": promo.kind.value,
            "percent": promo.percent,
            "is_active": promo.is_active,
        },
    )
    await session.commit()
    return PromoCodeRead.model_validate(promo)


@router.patch("/promo-codes/{promo_id}", response_model=PromoCodeRead)
async def update_promo_code(
    payload: PromoCodeUpdate,
    promo_id: UUID,
    session: SessionDep,
    admin: SuperAdmin,
) -> PromoCodeRead:
    promo = await repository.get_promo_code_by_id(session, promo_id)
    if promo is None:
        raise NotFoundError("Промокод не найден")
    changes = payload.model_dump(exclude_unset=True)
    if "code" in changes and changes["code"] != promo.code:
        existing = await session.scalar(
            select(PromoCode).where(PromoCode.code == changes["code"], PromoCode.id != promo.id)
        )
        if existing is not None:
            raise ConflictError("Промокод с таким кодом уже существует")
    for field, value in changes.items():
        setattr(promo, field, value)
    record_audit(
        session,
        actor=admin,
        workspace_id=None,
        action="billing.promo_updated",
        target_type="promo_code",
        target_id=str(promo.id),
        details={"code": promo.code, "fields": sorted(changes)},
    )
    await session.commit()
    return PromoCodeRead.model_validate(promo)


@router.delete(
    "/promo-codes/{promo_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={
        409: {
            "model": ErrorResponse,
            "description": "Промокод использован: деактивируйте его через is_active=false",
        },
    },
)
async def delete_promo_code(
    promo_id: UUID,
    session: SessionDep,
    admin: SuperAdmin,
) -> Response:
    promo = await repository.get_promo_code_by_id(session, promo_id)
    if promo is None:
        raise NotFoundError("Промокод не найден")
    if await repository.promo_code_in_use(session, promo.id):
        raise ConflictError(
            "Промокод уже использован: удалить нельзя, деактивируйте его (is_active=false)",
            code="promo_code_in_use",
        )
    await session.delete(promo)
    record_audit(
        session,
        actor=admin,
        workspace_id=None,
        action="billing.promo_deleted",
        target_type="promo_code",
        target_id=str(promo.id),
        details={"code": promo.code},
    )
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
