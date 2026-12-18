"""Единый баланс аккаунта: цена запроса, списание, пополнение и промокоды."""

from dataclasses import dataclass
from datetime import timedelta
from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import or_, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.attributes import set_committed_value
from sqlalchemy.orm.util import has_identity

from app.core.config import Settings
from app.core.errors import (
    BadRequestError,
    ConflictError,
    InsufficientFundsError,
    PromoCodeInvalidError,
)
from app.modules.billing import repository
from app.modules.billing.models import (
    DEFAULT_REQUEST_PRICE_MINOR,
    BalanceTransaction,
    BillingSetting,
    PromoCode,
    PromoRedemption,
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
class PriceQuote:
    """Цена запроса до вызова LLM: базовая, со скидкой аккаунта и сам промокод."""

    base_price_minor: int
    price_minor: int
    promo: PromoCode | None = None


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


def ensure_funds(workspace: Workspace, price_minor: int | None = None) -> None:
    """Баланс меньше цены запроса блокирует ответы во всех каналах.

    Без известной цены требуется хотя бы одна копейка: цена запроса всегда положительна,
    кроме стопроцентной скидки, которая проверяется уже с посчитанной ценой.
    """
    balance = balance_minor(workspace)
    required = 1 if price_minor is None else max(0, price_minor)
    if balance < required:
        details: dict[str, int] = {"balance_minor": balance}
        if price_minor is not None:
            details["price_minor"] = required
        raise InsufficientFundsError(details=details)


async def active_discount(session: AsyncSession, workspace: Workspace) -> PromoCode | None:
    """Действующая скидка аккаунта: промокод активен и срок активации не истёк."""
    if workspace.discount_promo_code_id is None:
        return None
    if workspace.discount_until is not None and workspace.discount_until <= utcnow():
        return None
    promo = await repository.get_promo_code_by_id(session, workspace.discount_promo_code_id)
    if promo is None or not promo.is_active or promo.kind != PromoCodeKind.DISCOUNT:
        return None
    if promo.expires_at is not None and promo.expires_at <= utcnow():
        return None
    return promo


def price_with_discount(base_price_minor: int, promo: PromoCode | None) -> int:
    """Цена со скидкой округляется математически до копейки: половина — вверх."""
    if promo is None:
        return base_price_minor
    return max(0, (base_price_minor * (100 - promo.percent) + 50) // 100)


def bonus_minor(amount_minor: int, promo: PromoCode | None) -> int:
    """Бонус к пополнению тоже округляется до копейки: половина — вверх."""
    if promo is None:
        return 0
    return (amount_minor * promo.percent + 50) // 100


async def price_quote(
    session: AsyncSession, workspace: Workspace, settings: Settings | None = None
) -> PriceQuote:
    """Цена запроса с учётом активной скидки — считается до вызова LLM."""
    base_price = await request_price_minor(session, settings)
    promo = await active_discount(session, workspace)
    return PriceQuote(
        base_price_minor=base_price,
        price_minor=price_with_discount(base_price, promo),
        promo=promo,
    )


async def charge_request(
    session: AsyncSession,
    workspace: Workspace,
    *,
    request_log_id: UUID | None = None,
    quote: PriceQuote | None = None,
) -> Charge:
    """Списывает цену запроса атомарно и фиксирует базовую и итоговую цену.

    Баланс уменьшается одним `UPDATE ... RETURNING` с условием `balance_minor >= price`:
    параллельные списания не теряют друг друга, а списание дороже баланса не проходит.
    Повторный вызов для того же `request_log_id` второй раз не списывает.
    """
    if request_log_id is not None:
        charged = await repository.get_charge_by_request_log(session, request_log_id)
        if charged is not None:
            return _charge_from_transaction(charged)
    price = quote if quote is not None else await price_quote(session, workspace)
    try:
        async with session.begin_nested():
            balance_after = await _credit_balance(session, workspace.id, -price.price_minor)
            if balance_after is None:
                raise InsufficientFundsError(
                    details={
                        "balance_minor": balance_minor(workspace),
                        "price_minor": price.price_minor,
                    }
                )
            await repository.create_transaction(
                session,
                workspace_id=workspace.id,
                kind=BalanceTransactionKind.CHARGE,
                amount_minor=-price.price_minor,
                balance_after_minor=balance_after,
                base_price_minor=price.base_price_minor,
                price_minor=price.price_minor,
                promo_code_id=price.promo.id if price.promo is not None else None,
                request_log_id=request_log_id,
            )
    except IntegrityError:
        # Параллельная доставка того же задания успела списать: второй раз не списываем.
        charged = (
            await repository.get_charge_by_request_log(session, request_log_id)
            if request_log_id is not None
            else None
        )
        if charged is None:
            raise
        return _charge_from_transaction(charged)
    _apply_balance(workspace, balance_after)
    return Charge(
        base_price_minor=price.base_price_minor,
        price_minor=price.price_minor,
        charged_minor=price.price_minor,
    )


async def top_up(
    session: AsyncSession,
    workspace: Workspace,
    *,
    amount_minor: int,
    promo_code: str | None = None,
    comment: str | None = None,
    created_by: "User | None" = None,
    idempotency_key: str | None = None,
) -> TopUpResult:
    """Ручное начисление: сумма и бонус по промокоду BONUS отдельными транзакциями.

    Повтор с тем же `idempotency_key` возвращает первое начисление без второго зачисления.
    """
    if amount_minor <= 0:
        raise BadRequestError("Сумма пополнения должна быть больше нуля")
    key = (idempotency_key or "").strip() or None
    if key is not None:
        replayed = await _replay_top_up(session, key, workspace.id)
        if replayed is not None:
            return replayed

    promo = await _bonus_promo(session, normalize_promo_code(promo_code)) if promo_code else None
    bonus = bonus_minor(amount_minor, promo)
    created_at = utcnow()
    created_by_id = created_by.id if created_by is not None else None
    try:
        async with session.begin_nested():
            if promo is not None:
                await _redeem_promo(session, promo, workspace)
            balance = await _credit_balance(session, workspace.id, amount_minor)
            if balance is None:
                raise BadRequestError("Workspace не найден", code="workspace_not_found")
            await repository.create_transaction(
                session,
                workspace_id=workspace.id,
                kind=BalanceTransactionKind.TOPUP,
                amount_minor=amount_minor,
                balance_after_minor=balance,
                comment=comment,
                created_by_id=created_by_id,
                created_at=created_at,
                idempotency_key=key,
            )
            if promo is not None and bonus:
                balance = await _credit_balance(session, workspace.id, bonus)
                if balance is None:
                    raise BadRequestError("Workspace не найден", code="workspace_not_found")
                await repository.create_transaction(
                    session,
                    workspace_id=workspace.id,
                    kind=BalanceTransactionKind.BONUS,
                    amount_minor=bonus,
                    balance_after_minor=balance,
                    promo_code_id=promo.id,
                    comment=f"Бонус по промокоду {promo.code}: {promo.percent}%",
                    created_by_id=created_by_id,
                    created_at=created_at,
                )
    except IntegrityError:
        replayed = await _replay_top_up(session, key, workspace.id) if key is not None else None
        if replayed is None:
            raise
        return replayed
    _apply_balance(workspace, balance)
    return TopUpResult(
        credited_minor=amount_minor + bonus,
        bonus_minor=bonus,
        balance_minor=balance,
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
    await _redeem_promo(session, promo, workspace)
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
    quote = await price_quote(session, workspace, settings)
    promo = quote.promo
    return WorkspaceBillingRead(
        workspace_id=workspace.id,
        balance_minor=balance_minor(workspace),
        request_price_minor=quote.base_price_minor,
        price_minor=quote.price_minor,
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


def _promo_error(message: str, code: str) -> PromoCodeInvalidError:
    return PromoCodeInvalidError(message, code=code)


async def _redeem_promo(session: AsyncSession, promo: PromoCode, workspace: Workspace) -> None:
    """Погашает промокод аккаунтом: счётчик и запись погашения атомарны.

    Один код — одно погашение на аккаунт независимо от того, скидка это или бонус.
    """
    if promo.expires_at is not None and promo.expires_at <= utcnow():
        raise _promo_error("Срок действия промокода истёк", "promo_code_expired")
    if promo.max_redemptions is not None and promo.redemptions_count >= promo.max_redemptions:
        raise _promo_error("Промокод исчерпан: достигнут лимит погашений", "promo_code_exhausted")
    if await repository.promo_redemption_exists(session, promo.id, workspace.id):
        raise _promo_error("Промокод уже использован на этом аккаунте", "promo_code_already_used")
    try:
        async with session.begin_nested():
            result = await session.execute(
                update(PromoCode)
                .where(
                    PromoCode.id == promo.id,
                    or_(
                        PromoCode.max_redemptions.is_(None),
                        PromoCode.redemptions_count < PromoCode.max_redemptions,
                    ),
                )
                .values(redemptions_count=PromoCode.redemptions_count + 1)
                .returning(PromoCode.redemptions_count)
            )
            if result.scalar_one_or_none() is None:
                raise _promo_error(
                    "Промокод исчерпан: достигнут лимит погашений", "promo_code_exhausted"
                )
            session.add(PromoRedemption(promo_code_id=promo.id, workspace_id=workspace.id))
            await session.flush()
    except IntegrityError as exc:
        raise _promo_error(
            "Промокод уже использован на этом аккаунте", "promo_code_already_used"
        ) from exc


async def _credit_balance(
    session: AsyncSession, workspace_id: UUID, delta_minor: int
) -> int | None:
    """Атомарно меняет баланс и возвращает новое значение; None — баланс недостаточен."""
    conditions = [Workspace.id == workspace_id]
    if delta_minor < 0:
        conditions.append(Workspace.balance_minor >= -delta_minor)
    result = await session.execute(
        update(Workspace)
        .where(*conditions)
        .values(balance_minor=Workspace.balance_minor + delta_minor)
        .returning(Workspace.balance_minor)
        .execution_options(synchronize_session=False)
    )
    return result.scalar_one_or_none()


def _charge_from_transaction(transaction: BalanceTransaction) -> Charge:
    return Charge(
        base_price_minor=transaction.base_price_minor or 0,
        price_minor=transaction.price_minor or 0,
        charged_minor=-transaction.amount_minor,
    )


def _apply_balance(workspace: Workspace, balance_after: int | None) -> None:
    """Синхронизирует объект в сессии с балансом из RETURNING, не помечая его изменённым."""
    if balance_after is not None and has_identity(workspace):
        set_committed_value(workspace, "balance_minor", balance_after)


async def _replay_top_up(
    session: AsyncSession, idempotency_key: str, workspace_id: UUID
) -> TopUpResult | None:
    """Повтор пополнения с тем же ключом: отдаём сохранённый результат без зачисления.

    Ключ глобальный: тот же ключ для другого аккаунта — конфликт, а не чужое пополнение.
    """
    topup = await repository.get_transaction_by_idempotency_key(session, idempotency_key)
    if topup is None:
        return None
    if topup.workspace_id != workspace_id:
        raise ConflictError(
            "Idempotency-Key уже использован для другого аккаунта",
            code="idempotency_key_conflict",
        )
    bonus_transaction = await repository.get_bonus_of_topup(
        session, topup.workspace_id, topup.created_at
    )
    bonus = bonus_transaction.amount_minor if bonus_transaction is not None else 0
    promo = None
    if bonus_transaction is not None and bonus_transaction.promo_code_id is not None:
        promo = await repository.get_promo_code_by_id(session, bonus_transaction.promo_code_id)
    # Баланс мог измениться после пополнения: реплей отдаёт текущий, а не исходный.
    current_balance = await repository.get_workspace_balance_minor(session, topup.workspace_id)
    return TopUpResult(
        credited_minor=topup.amount_minor + bonus,
        bonus_minor=bonus,
        balance_minor=topup.balance_after_minor if current_balance is None else current_balance,
        promo_code=promo,
    )
