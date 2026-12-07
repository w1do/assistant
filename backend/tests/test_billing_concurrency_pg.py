"""Конкурентность биллинга на настоящем PostgreSQL: гонки идут в отдельных соединениях.

Тесты пропускаются без `TEST_PG_URL`. Для прогона нужна временная база с применёнными
миграциями: `TEST_PG_URL=postgresql+asyncpg://… uv run pytest` с этим файлом.
"""

import asyncio
import os
from collections.abc import AsyncIterator, Awaitable, Callable, Sequence
from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.db import normalize_async_database_url
from app.core.errors import ConflictError, InsufficientFundsError, PromoCodeInvalidError
from app.modules.assistants.models import Assistant
from app.modules.billing import service as billing_service
from app.modules.billing.models import BalanceTransaction, PromoCode, PromoRedemption
from app.modules.billing.service import Charge, PriceQuote, TopUpResult
from app.modules.chat.models import RequestLog
from app.modules.public_api import service as public_api_service
from app.modules.public_api.models import ApiKey
from app.modules.users.models import User
from app.modules.workspaces.models import Workspace
from app.shared.enums import BalanceTransactionKind, Channel, PromoCodeKind, RequestStatus
from app.workers.tasks import _claim_api_task

CONCURRENCY = 20
REQUEST_PRICE_MINOR = 10
PROMO_PERCENT = 20
# Цена передаётся явно: тест проверяет гонки, а не чтение настроек биллинга.
PRICE = PriceQuote(base_price_minor=REQUEST_PRICE_MINOR, price_minor=REQUEST_PRICE_MINOR)
PARALLEL_TIMEOUT_SECONDS = 60

pytestmark = pytest.mark.skipif(
    not os.getenv("TEST_PG_URL"),
    reason="конкурентность проверяется только на PostgreSQL: задайте TEST_PG_URL",
)


@pytest.fixture
async def pg_factory() -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    """Фабрика сессий на TEST_PG_URL: пул вмещает все параллельные попытки."""
    engine = create_async_engine(
        normalize_async_database_url(os.environ["TEST_PG_URL"]),
        pool_size=CONCURRENCY + 5,
        max_overflow=CONCURRENCY + 5,
    )
    try:
        yield async_sessionmaker(engine, expire_on_commit=False, autoflush=False)
    finally:
        await engine.dispose()


async def run_parallel[T](
    pg_factory: async_sessionmaker[AsyncSession],
    attempts: Sequence[Callable[[AsyncSession], Awaitable[T]]],
) -> list[T]:
    """Запускает попытки одновременно: своя сессия, соединение и общий барьер старта."""
    barrier = asyncio.Barrier(len(attempts))

    async def run(attempt: Callable[[AsyncSession], Awaitable[T]]) -> T:
        async with pg_factory() as session:
            await barrier.wait()
            return await attempt(session)

    gathered = asyncio.gather(*(run(attempt) for attempt in attempts))
    return list(await asyncio.wait_for(gathered, timeout=PARALLEL_TIMEOUT_SECONDS))


async def seed_account(
    pg_factory: async_sessionmaker[AsyncSession], *, balance_minor: int = 0
) -> UUID:
    async with pg_factory() as session:
        user = User(
            email=f"race-{uuid4().hex}@example.com",
            password_hash="hash",
            full_name="Владелец",
            is_email_confirmed=True,
            is_active=True,
        )
        session.add(user)
        await session.flush()
        workspace = Workspace(
            name="Аккаунт гонки",
            slug=f"race-{uuid4().hex[:12]}",
            owner_id=user.id,
            balance_minor=balance_minor,
        )
        session.add(workspace)
        await session.commit()
        return workspace.id


async def seed_assistant(pg_factory: async_sessionmaker[AsyncSession], workspace_id: UUID) -> UUID:
    async with pg_factory() as session:
        assistant = Assistant(workspace_id=workspace_id, name="Ассистент гонки")
        session.add(assistant)
        await session.commit()
        return assistant.id


async def seed_request_log(
    pg_factory: async_sessionmaker[AsyncSession], workspace_id: UUID, assistant_id: UUID
) -> UUID:
    async with pg_factory() as session:
        log = RequestLog(
            workspace_id=workspace_id,
            assistant_id=assistant_id,
            channel=Channel.API,
            question="Сколько идёт доставка?",
            status=RequestStatus.PENDING,
        )
        session.add(log)
        await session.commit()
        return log.id


async def seed_promo(
    pg_factory: async_sessionmaker[AsyncSession], *, max_redemptions: int | None
) -> tuple[UUID, str]:
    async with pg_factory() as session:
        code = f"RACE-{uuid4().hex[:10].upper()}"
        promo = PromoCode(
            code=code,
            kind=PromoCodeKind.DISCOUNT,
            percent=PROMO_PERCENT,
            discount_days=7,
            max_redemptions=max_redemptions,
        )
        session.add(promo)
        await session.commit()
        return promo.id, code


async def account_balance(pg_factory: async_sessionmaker[AsyncSession], workspace_id: UUID) -> int:
    async with pg_factory() as session:
        workspace = await session.get(Workspace, workspace_id)
        assert workspace is not None
        return workspace.balance_minor


async def transactions(
    pg_factory: async_sessionmaker[AsyncSession], workspace_id: UUID
) -> list[BalanceTransaction]:
    async with pg_factory() as session:
        rows = await session.scalars(
            select(BalanceTransaction)
            .where(BalanceTransaction.workspace_id == workspace_id)
            .order_by(BalanceTransaction.created_at, BalanceTransaction.id)
        )
        return list(rows.all())


async def promo_state(
    pg_factory: async_sessionmaker[AsyncSession], promo_id: UUID
) -> tuple[int, int, int]:
    """Счётчик погашений, строки погашений и аккаунты со скидкой по промокоду."""
    async with pg_factory() as session:
        promo = await session.get(PromoCode, promo_id)
        assert promo is not None
        redemptions = await session.scalar(
            select(func.count())
            .select_from(PromoRedemption)
            .where(PromoRedemption.promo_code_id == promo_id)
        )
        accounts = await session.scalar(
            select(func.count())
            .select_from(Workspace)
            .where(Workspace.discount_promo_code_id == promo_id)
        )
    return promo.redemptions_count, int(redemptions or 0), int(accounts or 0)


async def active_keys_count(
    pg_factory: async_sessionmaker[AsyncSession], assistant_id: UUID
) -> int:
    async with pg_factory() as session:
        count = await session.scalar(
            select(func.count())
            .select_from(ApiKey)
            .where(ApiKey.assistant_id == assistant_id, ApiKey.is_active.is_(True))
        )
    return int(count or 0)


async def test_parallel_charges_stop_at_available_balance(
    pg_factory: async_sessionmaker[AsyncSession],
) -> None:
    """Баланса хватает ровно на 5 списаний: 20 гонок дают 5 успехов и не уводят в минус."""
    affordable = 5
    start_balance = affordable * REQUEST_PRICE_MINOR
    workspace_id = await seed_account(pg_factory, balance_minor=start_balance)

    async def attempt(session: AsyncSession) -> Charge | InsufficientFundsError:
        workspace = await session.get(Workspace, workspace_id)
        assert workspace is not None
        try:
            charge = await billing_service.charge_request(session, workspace, quote=PRICE)
            await session.commit()
            return charge
        except InsufficientFundsError as exc:
            await session.rollback()
            return exc

    results = await run_parallel(pg_factory, [attempt] * CONCURRENCY)

    charged = [result for result in results if isinstance(result, Charge)]
    rejected = [result for result in results if isinstance(result, InsufficientFundsError)]
    assert len(charged) == affordable
    assert len(rejected) == CONCURRENCY - affordable
    assert all(charge.charged_minor == REQUEST_PRICE_MINOR for charge in charged)

    rows = await transactions(pg_factory, workspace_id)
    assert [row.kind for row in rows] == [BalanceTransactionKind.CHARGE] * affordable
    assert all(row.amount_minor == -REQUEST_PRICE_MINOR for row in rows)
    # Каждое списание видит предыдущее: промежуточные балансы не повторяются.
    assert sorted(row.balance_after_minor for row in rows) == [
        index * REQUEST_PRICE_MINOR for index in range(affordable)
    ]
    assert await account_balance(pg_factory, workspace_id) == 0


async def test_parallel_charge_for_one_request_log_is_charged_once(
    pg_factory: async_sessionmaker[AsyncSession],
) -> None:
    """Повторная доставка одной задачи: одно списание, остальные вызовы — реплей."""
    workspace_id = await seed_account(pg_factory, balance_minor=100 * REQUEST_PRICE_MINOR)
    assistant_id = await seed_assistant(pg_factory, workspace_id)
    request_log_id = await seed_request_log(pg_factory, workspace_id, assistant_id)

    async def attempt(session: AsyncSession) -> Charge:
        workspace = await session.get(Workspace, workspace_id)
        assert workspace is not None
        charge = await billing_service.charge_request(
            session, workspace, request_log_id=request_log_id, quote=PRICE
        )
        await session.commit()
        return charge

    charges = await run_parallel(pg_factory, [attempt] * CONCURRENCY)

    assert [charge.charged_minor for charge in charges] == [REQUEST_PRICE_MINOR] * CONCURRENCY
    rows = await transactions(pg_factory, workspace_id)
    assert len(rows) == 1
    assert rows[0].request_log_id == request_log_id
    assert await account_balance(pg_factory, workspace_id) == (
        100 * REQUEST_PRICE_MINOR - REQUEST_PRICE_MINOR
    )


async def test_parallel_top_up_with_one_idempotency_key_credits_once(
    pg_factory: async_sessionmaker[AsyncSession],
) -> None:
    """Параллельные пополнения с одним Idempotency-Key зачисляют сумму один раз."""
    workspace_id = await seed_account(pg_factory)
    amount_minor = 500
    idempotency_key = f"race-{uuid4().hex}"

    async def attempt(session: AsyncSession) -> TopUpResult:
        workspace = await session.get(Workspace, workspace_id)
        assert workspace is not None
        result = await billing_service.top_up(
            session,
            workspace,
            amount_minor=amount_minor,
            idempotency_key=idempotency_key,
        )
        await session.commit()
        return result

    results = await run_parallel(pg_factory, [attempt] * CONCURRENCY)

    assert [result.credited_minor for result in results] == [amount_minor] * CONCURRENCY
    rows = await transactions(pg_factory, workspace_id)
    topups = [row for row in rows if row.kind == BalanceTransactionKind.TOPUP]
    assert len(topups) == 1
    assert topups[0].idempotency_key == idempotency_key
    assert topups[0].balance_after_minor == amount_minor
    assert await account_balance(pg_factory, workspace_id) == amount_minor


async def test_parallel_promo_activation_respects_global_limit(
    pg_factory: async_sessionmaker[AsyncSession],
) -> None:
    """Промокод с max_redemptions=1 активирует ровно один из двадцати аккаунтов."""
    promo_id, code = await seed_promo(pg_factory, max_redemptions=1)
    workspace_ids = list(
        await asyncio.gather(*(seed_account(pg_factory) for _ in range(CONCURRENCY)))
    )

    def activation(
        workspace_id: UUID,
    ) -> Callable[[AsyncSession], Awaitable[PromoCodeInvalidError | None]]:
        async def attempt(session: AsyncSession) -> PromoCodeInvalidError | None:
            workspace = await session.get(Workspace, workspace_id)
            assert workspace is not None
            try:
                await billing_service.activate_discount(session, workspace, code)
                await session.commit()
                return None
            except PromoCodeInvalidError as exc:
                await session.rollback()
                return exc

        return attempt

    outcomes = await run_parallel(pg_factory, [activation(wid) for wid in workspace_ids])

    failures = [outcome for outcome in outcomes if outcome is not None]
    assert outcomes.count(None) == 1
    assert len(failures) == CONCURRENCY - 1
    assert {failure.code for failure in failures} == {"promo_code_exhausted"}
    assert await promo_state(pg_factory, promo_id) == (1, 1, 1)


async def test_parallel_promo_activation_by_one_account_redeems_once(
    pg_factory: async_sessionmaker[AsyncSession],
) -> None:
    """Один аккаунт в двадцати одновременных активациях погашает промокод один раз."""
    promo_id, code = await seed_promo(pg_factory, max_redemptions=None)
    workspace_id = await seed_account(pg_factory)

    async def attempt(session: AsyncSession) -> PromoCodeInvalidError | None:
        workspace = await session.get(Workspace, workspace_id)
        assert workspace is not None
        try:
            await billing_service.activate_discount(session, workspace, code)
            await session.commit()
            return None
        except PromoCodeInvalidError as exc:
            await session.rollback()
            return exc

    outcomes = await run_parallel(pg_factory, [attempt] * CONCURRENCY)

    failures = [outcome for outcome in outcomes if outcome is not None]
    assert outcomes.count(None) == 1
    assert len(failures) == CONCURRENCY - 1
    assert {failure.code for failure in failures} == {"promo_code_already_used"}
    assert await promo_state(pg_factory, promo_id) == (1, 1, 1)


async def test_parallel_api_key_creation_allows_only_one_active_key(
    pg_factory: async_sessionmaker[AsyncSession],
) -> None:
    """Гонка за ключ ассистента: один успех, остальные — доменный 409."""
    workspace_id = await seed_account(pg_factory)
    assistant_id = await seed_assistant(pg_factory, workspace_id)

    async def attempt(session: AsyncSession) -> ApiKey | ConflictError:
        assistant = await session.get(Assistant, assistant_id)
        assert assistant is not None
        try:
            api_key, _value = await public_api_service.create_key(
                session, assistant=assistant, created_by_id=None
            )
            await session.commit()
            return api_key
        except ConflictError as exc:
            await session.rollback()
            return exc

    results = await run_parallel(pg_factory, [attempt] * CONCURRENCY)

    created = [result for result in results if isinstance(result, ApiKey)]
    conflicts = [result for result in results if isinstance(result, ConflictError)]
    assert len(created) == 1
    assert len(conflicts) == CONCURRENCY - 1
    assert {conflict.status_code for conflict in conflicts} == {409}
    assert await active_keys_count(pg_factory, assistant_id) == 1


async def test_parallel_task_claim_has_single_winner(
    pg_factory: async_sessionmaker[AsyncSession],
) -> None:
    """Захват задачи `UPDATE ... WHERE status='pending'`: processing достаётся одному."""
    workspace_id = await seed_account(pg_factory)
    assistant_id = await seed_assistant(pg_factory, workspace_id)
    request_log_id = await seed_request_log(pg_factory, workspace_id, assistant_id)

    async def attempt(session: AsyncSession) -> bool:
        return await _claim_api_task(session, request_log_id)

    results = await run_parallel(pg_factory, [attempt] * CONCURRENCY)

    assert results.count(True) == 1
    assert results.count(False) == CONCURRENCY - 1

    async with pg_factory() as session:
        log = await session.get(RequestLog, request_log_id)
        assert log is not None
        assert log.status == RequestStatus.PROCESSING
