"""Биллинг-харденинг: атомарные списания, округление, лимиты промокодов, идемпотентность."""

from datetime import timedelta
from uuid import UUID, uuid4

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import get_settings
from app.core.errors import InsufficientFundsError
from app.modules.assistants.models import Assistant
from app.modules.billing import repository, service
from app.modules.billing.models import BalanceTransaction, PromoCode
from app.modules.chat.models import RequestLog
from app.modules.users.models import User
from app.modules.workspaces.models import Workspace
from app.shared.enums import (
    BalanceTransactionKind,
    Channel,
    PromoCodeKind,
    RequestStatus,
)
from app.shared.time import utcnow
from tests.conftest import (
    auth_headers,
    create_api_key,
    create_assistant,
    create_workspace,
    register_and_login,
    top_up_balance,
)


@pytest.fixture(autouse=True)
def billing_hardening_env(monkeypatch) -> None:
    monkeypatch.setenv("OPENCODE_GO_BASE_URL", "https://llm.test/v1")
    monkeypatch.setenv("OPENCODE_GO_API_KEY", "global-key")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


async def seed_account(
    session_factory: async_sessionmaker[AsyncSession], *, balance_minor: int = 0
) -> UUID:
    """Аккаунт без HTTP: проверки сервиса биллинга идут напрямую."""
    async with session_factory() as session:
        user = User(
            email=f"seed-{uuid4()}@example.com",
            password_hash="hash",
            full_name="Владелец",
            is_email_confirmed=True,
            is_active=True,
        )
        session.add(user)
        await session.flush()
        workspace = Workspace(
            name="Аккаунт",
            slug=f"acct-{uuid4().hex[:12]}",
            owner_id=user.id,
            balance_minor=balance_minor,
        )
        session.add(workspace)
        await session.commit()
        return workspace.id


async def seed_request_log(
    session_factory: async_sessionmaker[AsyncSession], workspace_id: UUID
) -> UUID:
    async with session_factory() as session:
        assistant = Assistant(workspace_id=workspace_id, name="Ассистент", api_enabled=True)
        session.add(assistant)
        await session.flush()
        log = RequestLog(
            workspace_id=workspace_id,
            assistant_id=assistant.id,
            channel=Channel.API,
            question="Сколько идёт доставка?",
            status=RequestStatus.PENDING,
        )
        session.add(log)
        await session.commit()
        return log.id


async def workspace_state(
    session_factory: async_sessionmaker[AsyncSession], workspace_id: UUID
) -> tuple[int, list[tuple[BalanceTransactionKind, int, int]]]:
    """Баланс и расшифровка транзакций аккаунта."""
    async with session_factory() as session:
        workspace = await session.get(Workspace, workspace_id)
        assert workspace is not None
        rows = list(
            (
                await session.scalars(
                    select(BalanceTransaction)
                    .where(BalanceTransaction.workspace_id == workspace_id)
                    .order_by(BalanceTransaction.created_at, BalanceTransaction.id)
                )
            ).all()
        )
    return workspace.balance_minor, [
        (row.kind, row.amount_minor, row.balance_after_minor) for row in rows
    ]


async def create_admin_promo(client: AsyncClient, superadmin: dict, **payload: object) -> dict:
    response = await client.post(
        "/api/v1/admin/promo-codes",
        json=payload,
        headers=auth_headers(superadmin["token"]),
    )
    assert response.status_code == 201, response.text
    return response.json()


async def activate_promo(client: AsyncClient, superadmin: dict, workspace_id: str, code: str):
    return await client.post(
        f"/api/v1/workspaces/{workspace_id}/billing/promo-code",
        json={"code": code},
        headers=auth_headers(superadmin["token"]),
    )


def test_discount_and_bonus_round_half_up() -> None:
    discount = PromoCode(code="P33", kind=PromoCodeKind.DISCOUNT, percent=33)
    assert service.price_with_discount(10, discount) == 7
    assert service.price_with_discount(0, discount) == 0
    assert service.price_with_discount(10, None) == 10

    bonus = PromoCode(code="B50", kind=PromoCodeKind.BONUS, percent=50)
    assert service.bonus_minor(15, bonus) == 8
    assert service.bonus_minor(10, bonus) == 5
    assert service.bonus_minor(10, None) == 0


async def test_charges_count_from_database_not_from_stale_workspace(
    session_factory: async_sessionmaker[AsyncSession], billing_enforced
) -> None:
    """Списание считается от баланса в базе: устаревший объект в памяти его не возвращает."""
    workspace_id = await seed_account(session_factory, balance_minor=100)

    def stale_copy() -> Workspace:
        """Копия аккаунта, прочитанная раньше: в памяти у обеих копий баланс 100."""
        return Workspace(
            id=workspace_id,
            name="Аккаунт",
            slug="stale",
            owner_id=uuid4(),
            balance_minor=100,
        )

    async with session_factory() as session:
        first = await service.charge_request(session, stale_copy())
        second = await service.charge_request(session, stale_copy())
        await session.commit()

    assert (first.charged_minor, second.charged_minor) == (10, 10)
    balance, transactions = await workspace_state(session_factory, workspace_id)
    assert balance == 80
    assert [(kind, amount, after) for kind, amount, after in transactions] == [
        (BalanceTransactionKind.CHARGE, -10, 90),
        (BalanceTransactionKind.CHARGE, -10, 80),
    ]


async def test_charge_above_balance_is_rejected_atomically(
    session_factory: async_sessionmaker[AsyncSession], billing_enforced
) -> None:
    workspace_id = await seed_account(session_factory, balance_minor=5)

    async with session_factory() as session:
        workspace = await session.get(Workspace, workspace_id)
        assert workspace is not None
        with pytest.raises(InsufficientFundsError):
            await service.charge_request(session, workspace)
        await session.rollback()

    balance, transactions = await workspace_state(session_factory, workspace_id)
    assert balance == 5
    assert transactions == []


async def test_second_charge_for_same_request_log_is_skipped(
    session_factory: async_sessionmaker[AsyncSession], billing_enforced
) -> None:
    workspace_id = await seed_account(session_factory, balance_minor=100)
    request_log_id = await seed_request_log(session_factory, workspace_id)

    async with session_factory() as session:
        workspace = await session.get(Workspace, workspace_id)
        assert workspace is not None
        first = await service.charge_request(session, workspace, request_log_id=request_log_id)
        second = await service.charge_request(session, workspace, request_log_id=request_log_id)
        await session.commit()

    assert first.charged_minor == 10
    assert second.charged_minor == 10
    balance, transactions = await workspace_state(session_factory, workspace_id)
    assert balance == 90
    assert len(transactions) == 1


async def test_second_charge_transaction_for_same_log_is_blocked_by_database(
    session_factory: async_sessionmaker[AsyncSession], billing_enforced
) -> None:
    """Частичный уникальный индекс не даёт записать второе списание за ту же задачу."""
    workspace_id = await seed_account(session_factory, balance_minor=100)
    request_log_id = await seed_request_log(session_factory, workspace_id)

    async with session_factory() as session:
        workspace = await session.get(Workspace, workspace_id)
        assert workspace is not None
        await service.charge_request(session, workspace, request_log_id=request_log_id)
        with pytest.raises(IntegrityError):
            await repository.create_transaction(
                session,
                workspace_id=workspace_id,
                kind=BalanceTransactionKind.CHARGE,
                amount_minor=-10,
                balance_after_minor=80,
                request_log_id=request_log_id,
            )
        await session.rollback()

    _, transactions = await workspace_state(session_factory, workspace_id)
    assert len(transactions) == 1


async def test_expired_promo_is_rejected(client: AsyncClient, superadmin: dict) -> None:
    workspace = await create_workspace(client, superadmin["token"], "Срок промокода")
    await create_admin_promo(
        client,
        superadmin,
        code="expired",
        kind="discount",
        percent=20,
        expires_at=(utcnow() - timedelta(days=1)).isoformat(),
    )

    response = await activate_promo(client, superadmin, workspace["id"], "EXPIRED")

    assert response.status_code == 400, response.text
    assert response.json()["error"]["code"] == "promo_code_expired"


async def test_exhausted_promo_is_rejected(client: AsyncClient, superadmin: dict) -> None:
    first = await create_workspace(client, superadmin["token"], "Первый аккаунт")
    second = await create_workspace(client, superadmin["token"], "Второй аккаунт")
    created = await create_admin_promo(
        client, superadmin, code="once", kind="discount", percent=20, max_redemptions=1
    )

    used = await activate_promo(client, superadmin, first["id"], "ONCE")
    assert used.status_code == 200, used.text

    listed = await client.get(
        "/api/v1/admin/promo-codes", headers=auth_headers(superadmin["token"])
    )
    assert [item["redemptions_count"] for item in listed.json()] == [1]

    exhausted = await activate_promo(client, superadmin, second["id"], "ONCE")
    assert exhausted.status_code == 400, exhausted.text
    assert exhausted.json()["error"]["code"] == "promo_code_exhausted"
    assert created["redemptions_count"] == 0


async def test_promo_used_once_per_account(client: AsyncClient, superadmin: dict) -> None:
    workspace = await create_workspace(client, superadmin["token"], "Один аккаунт")
    await create_admin_promo(client, superadmin, code="twice", kind="bonus", percent=50)

    first = await top_up_balance(
        client,
        superadmin["token"],
        workspace["id"],
        amount_minor=1000,
        promo_code="TWICE",
    )
    assert first["balance_minor"] == 1500

    second = await client.post(
        f"/api/v1/admin/accounts/{workspace['id']}/balance",
        json={"amount_minor": 1000, "promo_code": "TWICE"},
        headers=auth_headers(superadmin["token"]),
    )
    assert second.status_code == 400, second.text
    assert second.json()["error"]["code"] == "promo_code_already_used"
    balance = await client.get(
        f"/api/v1/workspaces/{workspace['id']}/billing",
        headers=auth_headers(superadmin["token"]),
    )
    assert balance.json()["balance_minor"] == 1500


async def test_discount_promo_cannot_be_activated_twice(
    client: AsyncClient, superadmin: dict
) -> None:
    workspace = await create_workspace(client, superadmin["token"], "Повторная скидка")
    await create_admin_promo(
        client, superadmin, code="disk", kind="discount", percent=10, discount_days=7
    )

    assert (await activate_promo(client, superadmin, workspace["id"], "DISK")).status_code == 200
    second = await activate_promo(client, superadmin, workspace["id"], "DISK")
    assert second.status_code == 400, second.text
    assert second.json()["error"]["code"] == "promo_code_already_used"


async def test_promo_patch_rejects_explicit_null(client: AsyncClient, superadmin: dict) -> None:
    created = await create_admin_promo(
        client,
        superadmin,
        code="patch",
        kind="discount",
        percent=20,
        expires_at=(utcnow() + timedelta(days=10)).isoformat(),
        max_redemptions=5,
    )

    for field in ("code", "kind", "percent", "is_active"):
        response = await client.patch(
            f"/api/v1/admin/promo-codes/{created['id']}",
            json={field: None},
            headers=auth_headers(superadmin["token"]),
        )
        assert response.status_code == 422, (field, response.text)
        assert response.json()["error"]["code"] == "validation_failed"

    cleared = await client.patch(
        f"/api/v1/admin/promo-codes/{created['id']}",
        json={"expires_at": None, "max_redemptions": None},
        headers=auth_headers(superadmin["token"]),
    )
    assert cleared.status_code == 200, cleared.text
    assert cleared.json()["expires_at"] is None
    assert cleared.json()["max_redemptions"] is None


async def test_top_up_idempotency_key_credit_once(client: AsyncClient, superadmin: dict) -> None:
    workspace = await create_workspace(client, superadmin["token"], "Идемпотентность")
    await create_admin_promo(client, superadmin, code="idem", kind="bonus", percent=50)
    headers = {**auth_headers(superadmin["token"]), "Idempotency-Key": "topup-2026-12-07"}
    payload = {"amount_minor": 1000, "promo_code": "IDEM"}

    first = await client.post(
        f"/api/v1/admin/accounts/{workspace['id']}/balance", json=payload, headers=headers
    )
    assert first.status_code == 200, first.text
    assert first.json()["credited_minor"] == 1500

    second = await client.post(
        f"/api/v1/admin/accounts/{workspace['id']}/balance", json=payload, headers=headers
    )
    assert second.status_code == 200, second.text
    assert second.json() == first.json()

    balance = await client.get(
        f"/api/v1/workspaces/{workspace['id']}/billing",
        headers=auth_headers(superadmin["token"]),
    )
    assert balance.json()["balance_minor"] == 1500


async def test_top_up_idempotency_key_is_bounded(client: AsyncClient, superadmin: dict) -> None:
    workspace = await create_workspace(client, superadmin["token"], "Длинный ключ")
    response = await client.post(
        f"/api/v1/admin/accounts/{workspace['id']}/balance",
        json={"amount_minor": 100},
        headers={**auth_headers(superadmin["token"]), "Idempotency-Key": "k" * 129},
    )
    assert response.status_code == 422, response.text


async def test_idempotency_key_is_scoped_to_its_account(
    client: AsyncClient, superadmin: dict
) -> None:
    """Ключ глобальный: чужой аккаунт получает 409, а не чужое пополнение."""
    first = await create_workspace(client, superadmin["token"], "Первый плательщик")
    second = await create_workspace(client, superadmin["token"], "Второй плательщик")
    headers = {**auth_headers(superadmin["token"]), "Idempotency-Key": "shared-topup-2026"}
    payload = {"amount_minor": 1000}

    credited = await client.post(
        f"/api/v1/admin/accounts/{first['id']}/balance", json=payload, headers=headers
    )
    assert credited.status_code == 200, credited.text

    conflict = await client.post(
        f"/api/v1/admin/accounts/{second['id']}/balance", json=payload, headers=headers
    )
    assert conflict.status_code == 409, conflict.text
    assert conflict.json()["error"]["code"] == "idempotency_key_conflict"

    balance = await client.get(
        f"/api/v1/workspaces/{second['id']}/billing",
        headers=auth_headers(superadmin["token"]),
    )
    assert balance.json()["balance_minor"] == 0

    replay = await client.post(
        f"/api/v1/admin/accounts/{first['id']}/balance", json=payload, headers=headers
    )
    assert replay.status_code == 200, replay.text
    assert replay.json() == credited.json()


async def test_top_up_replay_returns_current_balance(
    client: AsyncClient,
    superadmin: dict,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """Повтор с ключом показывает текущий баланс, а не баланс на момент пополнения."""
    workspace = await create_workspace(client, superadmin["token"], "Текущий баланс")
    headers = {**auth_headers(superadmin["token"]), "Idempotency-Key": "replay-after-charge"}
    url = f"/api/v1/admin/accounts/{workspace['id']}/balance"

    first = await client.post(url, json={"amount_minor": 1000}, headers=headers)
    assert first.status_code == 200, first.text
    assert first.json()["balance_minor"] == 1000

    async with session_factory() as session:
        account = await session.get(Workspace, UUID(workspace["id"]))
        assert account is not None
        await service.charge_request(session, account)
        await session.commit()

    replay = await client.post(url, json={"amount_minor": 1000}, headers=headers)
    assert replay.status_code == 200, replay.text
    assert replay.json()["credited_minor"] == 1000
    assert replay.json()["balance_minor"] == 990


async def test_used_promo_code_cannot_be_deleted(client: AsyncClient, superadmin: dict) -> None:
    """Погашенный промокод не удаляется: админка подсказывает деактивацию."""
    workspace = await create_workspace(client, superadmin["token"], "Промокод в деле")
    created = await create_admin_promo(client, superadmin, code="used", kind="bonus", percent=10)
    await top_up_balance(
        client, superadmin["token"], workspace["id"], amount_minor=100, promo_code="USED"
    )

    deleted = await client.delete(
        f"/api/v1/admin/promo-codes/{created['id']}",
        headers=auth_headers(superadmin["token"]),
    )
    assert deleted.status_code == 409, deleted.text
    error = deleted.json()["error"]
    assert error["code"] == "promo_code_in_use"
    assert "is_active=false" in error["message"]

    disabled = await client.patch(
        f"/api/v1/admin/promo-codes/{created['id']}",
        json={"is_active": False},
        headers=auth_headers(superadmin["token"]),
    )
    assert disabled.status_code == 200, disabled.text
    assert disabled.json()["is_active"] is False


async def test_promo_code_with_transactions_cannot_be_deleted(
    client: AsyncClient,
    superadmin: dict,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """Транзакции по промокоду тоже защищают его от удаления."""
    workspace = await create_workspace(client, superadmin["token"], "Транзакции промокода")
    created = await create_admin_promo(client, superadmin, code="txn", kind="discount", percent=10)
    async with session_factory() as session:
        session.add(
            BalanceTransaction(
                workspace_id=UUID(workspace["id"]),
                kind=BalanceTransactionKind.CHARGE,
                amount_minor=-10,
                balance_after_minor=-10,
                promo_code_id=UUID(created["id"]),
            )
        )
        await session.commit()

    deleted = await client.delete(
        f"/api/v1/admin/promo-codes/{created['id']}",
        headers=auth_headers(superadmin["token"]),
    )
    assert deleted.status_code == 409, deleted.text
    assert deleted.json()["error"]["code"] == "promo_code_in_use"


async def test_owner_without_role_cannot_activate_promo(
    client: AsyncClient, superadmin: dict
) -> None:
    """Промокод активирует владелец аккаунта: обычный участник получает 403."""
    workspace = await create_workspace(client, superadmin["token"], "Права на промокод")
    outsider = await register_and_login(client, email="promo-outsider@example.com")
    await create_admin_promo(client, superadmin, code="role", kind="discount", percent=10)

    response = await client.post(
        f"/api/v1/workspaces/{workspace['id']}/billing/promo-code",
        json={"code": "ROLE"},
        headers=auth_headers(outsider["token"]),
    )
    assert response.status_code == 403, response.text


async def test_balance_below_price_returns_402(
    client: AsyncClient, superadmin: dict, billing_enforced
) -> None:
    """Баланса меньше цены запроса недостаточно: ответ не формируется, списания нет."""
    workspace = await create_workspace(client, superadmin["token"], "Мало денег")
    assistant = await create_assistant(client, superadmin["token"], workspace["id"])
    await top_up_balance(client, superadmin["token"], workspace["id"], amount_minor=5)
    created = await create_api_key(client, superadmin["token"], workspace["id"], assistant["id"])

    response = await client.post(
        "/api/v1/public/assistant/query",
        json={
            "assistant_id": assistant["id"],
            "message": "Сколько идёт доставка?",
            "external_user_id": "avito-user-1",
        },
        headers=auth_headers(created["key"]),
    )

    assert response.status_code == 402, response.text
    assert response.json()["error"]["code"] == "insufficient_funds"
    balance = await client.get(
        f"/api/v1/workspaces/{workspace['id']}/billing",
        headers=auth_headers(superadmin["token"]),
    )
    assert balance.json()["balance_minor"] == 5


async def test_openapi_declares_billing_error_responses(client: AsyncClient) -> None:
    schema = (await client.get("/openapi.json")).json()

    assert "409" in schema["paths"]["/api/v1/admin/promo-codes"]["post"]["responses"]
    assert (
        "400"
        in schema["paths"]["/api/v1/admin/accounts/{workspace_id}/balance"]["post"]["responses"]
    )
    assert (
        "400"
        in schema["paths"]["/api/v1/workspaces/{workspace_id}/billing/promo-code"]["post"][
            "responses"
        ]
    )
    assert (
        "409"
        in schema["paths"]["/api/v1/admin/accounts/{workspace_id}/balance"]["post"]["responses"]
    )
    assert "409" in schema["paths"]["/api/v1/admin/promo-codes/{promo_id}"]["delete"]["responses"]


async def test_balance_spent_between_check_and_charge_closes_log(
    client: AsyncClient,
    superadmin: dict,
    session_factory: async_sessionmaker[AsyncSession],
    billing_enforced,
    monkeypatch,
) -> None:
    """Проверка прошла на устаревшем балансе, списание не прошло — журнал закрыт отказом."""
    workspace = await create_workspace(client, superadmin["token"], "Гонка баланса")
    assistant = await create_assistant(client, superadmin["token"], workspace["id"])
    created = await create_api_key(client, superadmin["token"], workspace["id"], assistant["id"])
    # В базе баланс 0, но проверка видит прочитанные раньше 100 копеек: списание упадёт.
    monkeypatch.setattr(service, "balance_minor", lambda workspace: 100)

    response = await client.post(
        "/api/v1/public/assistant/query",
        json={
            "assistant_id": assistant["id"],
            "message": "Сколько идёт доставка?",
            "external_user_id": "avito-user-1",
        },
        headers=auth_headers(created["key"]),
    )

    assert response.status_code == 402, response.text
    assert response.json()["error"]["code"] == "insufficient_funds"
    async with session_factory() as session:
        log = await session.scalar(select(RequestLog))
        charges = list(
            (
                await session.scalars(
                    select(BalanceTransaction).where(
                        BalanceTransaction.kind == BalanceTransactionKind.CHARGE
                    )
                )
            ).all()
        )
    assert log is not None
    assert log.status == RequestStatus.FAILED
    assert log.error_code == "insufficient_funds"
    assert charges == []
