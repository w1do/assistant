"""Запросы к балансу, транзакциям и промокодам."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import Select, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.billing.models import (
    BalanceTransaction,
    BillingSetting,
    PromoCode,
    PromoRedemption,
)
from app.modules.users.models import User
from app.modules.workspaces.models import Workspace
from app.shared.enums import BalanceTransactionKind
from app.shared.pagination import PageParams


def transactions_stmt(workspace_id: UUID) -> Select:
    return (
        select(BalanceTransaction)
        .where(BalanceTransaction.workspace_id == workspace_id)
        .order_by(BalanceTransaction.created_at.desc())
    )


def promo_codes_stmt() -> Select:
    return select(PromoCode).order_by(PromoCode.created_at.desc())


def accounts_stmt(search: str | None = None) -> Select:
    """Аккаунты платформы (Workspace) с балансом; поиск по названию, слагу и почте владельца."""
    stmt = (
        select(Workspace, User.email)
        .join(User, User.id == Workspace.owner_id)
        .order_by(Workspace.created_at.asc())
    )
    if search:
        pattern = f"%{search.strip().lower()}%"
        stmt = stmt.where(
            or_(
                func.lower(Workspace.name).like(pattern),
                func.lower(Workspace.slug).like(pattern),
                func.lower(User.email).like(pattern),
            )
        )
    return stmt


async def get_billing_setting(session: AsyncSession) -> BillingSetting | None:
    return await session.get(BillingSetting, 1)


async def list_accounts(
    session: AsyncSession, params: PageParams, search: str | None = None
) -> list[tuple[Workspace, str]]:
    """Аккаунты с почтой владельца: пара (Workspace, email) на строку."""
    stmt = accounts_stmt(search).offset(params.offset).limit(params.page_size)
    rows = await session.execute(stmt)
    return [(workspace, email) for workspace, email in rows.all()]


async def get_promo_code(session: AsyncSession, *, code: str) -> PromoCode | None:
    return await session.scalar(
        select(PromoCode).where(func.lower(PromoCode.code) == code.strip().lower())
    )


async def get_promo_code_by_id(session: AsyncSession, promo_id: UUID) -> PromoCode | None:
    return await session.get(PromoCode, promo_id)


async def create_transaction(session: AsyncSession, **fields) -> BalanceTransaction:
    transaction = BalanceTransaction(**fields)
    session.add(transaction)
    await session.flush()
    return transaction


async def get_charge_by_request_log(
    session: AsyncSession, request_log_id: UUID
) -> BalanceTransaction | None:
    """Списание по задаче, если оно уже было: журнал задачи списывается один раз."""
    return await session.scalar(
        select(BalanceTransaction).where(
            BalanceTransaction.request_log_id == request_log_id,
            BalanceTransaction.kind == BalanceTransactionKind.CHARGE,
        )
    )


async def get_transaction_by_idempotency_key(
    session: AsyncSession, idempotency_key: str
) -> BalanceTransaction | None:
    """Пополнение с этим Idempotency-Key, если оно уже прошло."""
    return await session.scalar(
        select(BalanceTransaction).where(
            BalanceTransaction.idempotency_key == idempotency_key,
            BalanceTransaction.kind == BalanceTransactionKind.TOPUP,
        )
    )


async def get_workspace_balance_minor(session: AsyncSession, workspace_id: UUID) -> int | None:
    """Баланс аккаунта из базы: реплей пополнения показывает текущее значение."""
    return await session.scalar(select(Workspace.balance_minor).where(Workspace.id == workspace_id))


async def get_bonus_of_topup(
    session: AsyncSession, workspace_id: UUID, created_at: datetime
) -> BalanceTransaction | None:
    """Бонус той же операции пополнения: транзакции пишутся с одним `created_at`."""
    return await session.scalar(
        select(BalanceTransaction).where(
            BalanceTransaction.workspace_id == workspace_id,
            BalanceTransaction.kind == BalanceTransactionKind.BONUS,
            BalanceTransaction.created_at == created_at,
        )
    )


async def promo_redemption_exists(
    session: AsyncSession, promo_code_id: UUID, workspace_id: UUID
) -> bool:
    """Промокод уже погашался этим аккаунтом."""
    redemption = await session.scalar(
        select(PromoRedemption.id).where(
            PromoRedemption.promo_code_id == promo_code_id,
            PromoRedemption.workspace_id == workspace_id,
        )
    )
    return redemption is not None


async def promo_code_in_use(session: AsyncSession, promo_code_id: UUID) -> bool:
    """Промокод участвовал в биллинге: были погашения аккаунтами или транзакции по нему."""
    redemption = await session.scalar(
        select(PromoRedemption.id).where(PromoRedemption.promo_code_id == promo_code_id).limit(1)
    )
    if redemption is not None:
        return True
    transaction = await session.scalar(
        select(BalanceTransaction.id)
        .where(BalanceTransaction.promo_code_id == promo_code_id)
        .limit(1)
    )
    return transaction is not None
