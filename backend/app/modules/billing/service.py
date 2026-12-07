"""Единый баланс аккаунта: цена запроса, списание, пополнение и промокоды."""

from dataclasses import dataclass
from datetime import timedelta
from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import (
    BadRequestError,
    InsufficientFundsError,
    PromoCodeInvalidError,
)
from app.modules.billing import repository
from app.modules.billing.models import (
    DEFAULT_REQUEST_PRICE_MINOR,
    BillingSetting,
    PromoCode,
)
from app.modules.billing.schemas import (
    BillingDiscountRead,
    WorkspaceBillingRead,
    normalize_promo_code,
)
from app.modules.workspaces.models import Workspace
from app.shared.enums import BalanceTransactionKind, PromoCodeKind
from app.shared.time import utcnow

if TYPE_CHECKING:  # pragma: no cover - только для типов
    from app.modules.users.models import User


@dataclass(frozen=True)
class Charge:
    """Списание за ответ: базовая цена, цена со скидкой и фактически списанная сумма."""

    base_price_minor: int
    price_minor: int
    charged_minor: int

    @classmethod
    def free(cls) -> "Charge":
        """Grace-период: цена считается нулевой, транзакция не создаётся."""
        return cls(base_price_minor=0, price_minor=0, charged_minor=0)


@dataclass(frozen=True)
class TopUpResult:
    """Итог пополнения: начисленная сумма, бонус по промокоду и новый баланс."""

    credited_minor: int
    bonus_minor: int
    balance_minor: int
    promo_code: PromoCode | None = None


async def request_price_minor(session: AsyncSession, settings: Settings | None = None) -> int:
    """Цена запроса из настроек админки; до первого сохранения — значение по умолчанию."""
    setting = await repository.get_billing_setting(session)
    if setting is not None:
        return int(setting.request_price_minor)
    if settings is not None:
        return int(settings.billing_request_price_minor)
    return DEFAULT_REQUEST_PRICE_MINOR


async def set_request_price_minor(session: AsyncSession, price_minor: int) -> BillingSetting:
    """Новая цена применяется к последующим списаниям, старые транзакции не меняются."""
    if price_minor < 0:
        raise BadRequestError("Цена запроса не может быть отрицательной")
    setting = await repository.get_billing_setting(session)
    if setting is None:
        setting = BillingSetting(id=1, request_price_minor=price_minor)
        session.add(setting)
    else:
        setting.request_price_minor = price_minor
    await session.flush()
    return setting


def balance_minor(workspace: Workspace) -> int:
    return int(workspace.balance_minor or 0)


def ensure_funds(workspace: Workspace) -> None:
    """Баланс ≤ 0 блокирует ответы во всех каналах."""
    if balance_minor(workspace) <= 0:
        raise InsufficientFundsError(details={"balance_minor": balance_minor(workspace)})


async def active_discount(session: AsyncSession, workspace: Workspace) -> PromoCode | None:
    """Действующая скидка аккаунта: промокод активен и срок активации не истёк."""
    if workspace.discount_promo_code_id is None:
        return None
    if workspace.discount_until is not None and workspace.discount_until <= utcnow():
        return None
    promo = await repository.get_promo_code_by_id(session, workspace.discount_promo_code_id)
    if promo is None or not promo.is_active or promo.kind != PromoCodeKind.DISCOUNT:
        return None
    return promo


def price_with_discount(base_price_minor: int, promo: PromoCode | None) -> int:
    if promo is None:
        return base_price_minor
    discounted = base_price_minor * (100 - promo.percent) // 100
    return max(0, discounted)


async def charge_request(
    session: AsyncSession,
    workspace: Workspace,
    *,
    request_log_id: UUID | None = None,
) -> Charge:
    """Списывает цену запроса после успешного ответа и фиксирует базовую и итоговую цену."""
    base_price = await request_price_minor(session)
    promo = await active_discount(session, workspace)
    price = price_with_discount(base_price, promo)
    workspace.balance_minor = balance_minor(workspace) - price
    await repository.create_transaction(
        session,
        workspace_id=workspace.id,
        kind=BalanceTransactionKind.CHARGE,
        amount_minor=-price,
        balance_after_minor=workspace.balance_minor,
        base_price_minor=base_price,
        price_minor=price,
        promo_code_id=promo.id if promo is not None else None,
        request_log_id=request_log_id,
    )
    return Charge(base_price_minor=base_price, price_minor=price, charged_minor=price)


async def top_up(
    session: AsyncSession,
    workspace: Workspace,
    *,
    amount_minor: int,
    promo_code: str | None = None,
    comment: str | None = None,
    created_by: "User | None" = None,
) -> TopUpResult:
    """Ручное начисление: сумма пополнения и бонус по промокоду BONUS отдельными транзакциями."""
    if amount_minor <= 0:
        raise BadRequestError("Сумма пополнения должна быть больше нуля")
    promo = await _bonus_promo(session, normalize_promo_code(promo_code)) if promo_code else None
    bonus = amount_minor * promo.percent // 100 if promo is not None else 0

    workspace.balance_minor = balance_minor(workspace) + amount_minor
    await repository.create_transaction(
        session,
        workspace_id=workspace.id,
        kind=BalanceTransactionKind.TOPUP,
        amount_minor=amount_minor,
        balance_after_minor=workspace.balance_minor,
        comment=comment,
        created_by_id=created_by.id if created_by is not None else None,
    )
    if bonus:
        workspace.balance_minor = balance_minor(workspace) + bonus
        await repository.create_transaction(
            session,
            workspace_id=workspace.id,
            kind=BalanceTransactionKind.BONUS,
            amount_minor=bonus,
            balance_after_minor=workspace.balance_minor,
            promo_code_id=promo.id,
            comment=f"Бонус по промокоду {promo.code}: {promo.percent}%",
            created_by_id=created_by.id if created_by is not None else None,
        )
    return TopUpResult(
        credited_minor=amount_minor + bonus,
        bonus_minor=bonus,
        balance_minor=workspace.balance_minor,
        promo_code=promo,
    )


async def activate_discount(session: AsyncSession, workspace: Workspace, code: str) -> PromoCode:
    """Активирует скидку на стоимость запроса для аккаунта на срок промокода."""
    promo = await repository.get_promo_code(session, code=code)
    if promo is None or not promo.is_active:
        raise PromoCodeInvalidError("Промокод не найден или отключён")
    if promo.kind != PromoCodeKind.DISCOUNT:
        raise PromoCodeInvalidError(
            "Промокод даёт бонус к пополнению: активируйте его при пополнении баланса"
        )
    workspace.discount_promo_code_id = promo.id
    workspace.discount_until = (
        utcnow() + timedelta(days=promo.discount_days) if promo.discount_days is not None else None
    )
    await session.flush()
    return promo


async def workspace_billing(
    session: AsyncSession, workspace: Workspace, settings: Settings | None = None
) -> WorkspaceBillingRead:
    """Баланс и действующая цена запроса для панели аккаунта."""
    base_price = await request_price_minor(session, settings)
    promo = await active_discount(session, workspace)
    return WorkspaceBillingRead(
        workspace_id=workspace.id,
        balance_minor=balance_minor(workspace),
        request_price_minor=base_price,
        price_minor=price_with_discount(base_price, promo),
        discount=(
            BillingDiscountRead(
                code=promo.code,
                percent=promo.percent,
                until=workspace.discount_until,
            )
            if promo is not None
            else None
        ),
    )


async def _bonus_promo(session: AsyncSession, code: str) -> PromoCode:
    promo = await repository.get_promo_code(session, code=code)
    if promo is None or not promo.is_active:
        raise PromoCodeInvalidError("Промокод не найден или отключён")
    if promo.kind != PromoCodeKind.BONUS:
        raise PromoCodeInvalidError("Промокод не даёт бонус к пополнению")
    return promo
