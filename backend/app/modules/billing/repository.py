"""Запросы к балансу, транзакциям и промокодам."""

from uuid import UUID

from sqlalchemy import Select, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.billing.models import BalanceTransaction, BillingSetting, PromoCode
from app.modules.users.models import User
from app.modules.workspaces.models import Workspace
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
