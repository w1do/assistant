"""Биллинг: цена запроса, списание за ответы, промокоды и блокировка баланса."""

from uuid import UUID

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import get_settings
from app.modules.assistants.models import Assistant
from app.modules.billing.models import BalanceTransaction
from app.modules.chat.models import RequestLog
from app.shared.enums import BalanceTransactionKind, Channel, RequestStatus
from tests.conftest import (
    VALID_BOT_TOKEN,
    auth_headers,
    create_api_key,
    create_assistant,
    create_workspace,
    register_and_login,
    top_up_balance,
)

SECRET_HEADER = "X-Telegram-Bot-Api-Secret-Token"
CHAT_ID = 909
ADMIN_ID = 101
NO_FUNDS_MARKER = "Баланс аккаунта исчерпан"


@pytest.fixture(autouse=True)
def billing_env(monkeypatch) -> None:
    monkeypatch.setenv("OPENCODE_GO_BASE_URL", "https://llm.test/v1")
    monkeypatch.setenv("OPENCODE_GO_API_KEY", "global-key")
    monkeypatch.setenv("TELEGRAM_WEBHOOK_BASE_URL", "https://panel.test")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


async def setup_workspace(
    client: AsyncClient, superadmin: dict, *, name: str = "Биллинг", bot_token: str | None = None
) -> tuple[dict, dict]:
    workspace = await create_workspace(client, superadmin["token"], name)
    assistant = await create_assistant(
        client, superadmin["token"], workspace["id"], bot_token=bot_token
    )
    return workspace, assistant


async def get_balance(client: AsyncClient, superadmin: dict, workspace_id: str) -> int:
    response = await client.get(
        f"/api/v1/workspaces/{workspace_id}/billing",
        headers=auth_headers(superadmin["token"]),
    )
    assert response.status_code == 200, response.text
    return response.json()["balance_minor"]


async def create_promo(
    client: AsyncClient,
    superadmin: dict,
    *,
    code: str,
    kind: str,
    percent: int,
    discount_days: int | None = None,
):
    payload = {"code": code, "kind": kind, "percent": percent}
    if discount_days is not None:
        payload["discount_days"] = discount_days
    response = await client.post(
        "/api/v1/admin/promo-codes",
        json=payload,
        headers=auth_headers(superadmin["token"]),
    )
    assert response.status_code == 201, response.text
    return response.json()


async def test_admin_sets_request_price(client: AsyncClient, superadmin: dict) -> None:
    saved = await client.put(
        "/api/v1/admin/billing/settings",
        json={"request_price_minor": 250},
        headers=auth_headers(superadmin["token"]),
    )
    assert saved.status_code == 200, saved.text
    assert saved.json()["request_price_minor"] == 250
    assert saved.json()["updated_at"] is not None

    current = await client.get(
        "/api/v1/admin/billing/settings", headers=auth_headers(superadmin["token"])
    )
    assert current.json()["request_price_minor"] == 250


async def test_invalid_price_is_rejected(client: AsyncClient, superadmin: dict) -> None:
    response = await client.put(
        "/api/v1/admin/billing/settings",
        json={"request_price_minor": -5},
        headers=auth_headers(superadmin["token"]),
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_failed"


async def test_admin_endpoints_require_superadmin(client: AsyncClient, superadmin: dict) -> None:
    owner = await register_and_login(client, email="billing-owner@example.com")
    response = await client.get("/api/v1/admin/accounts", headers=auth_headers(owner["token"]))
    assert response.status_code == 403


async def test_price_change_applies_to_next_charge(
    client: AsyncClient,
    superadmin: dict,
    session_factory: async_sessionmaker[AsyncSession],
    billing_enforced,
) -> None:
    workspace, assistant = await setup_workspace(client, superadmin)
    await top_up_balance(client, superadmin["token"], workspace["id"], amount_minor=1000)
    created = await create_api_key(client, superadmin["token"], workspace["id"], assistant["id"])
    headers = auth_headers(created["key"])
    payload = {
        "assistant_id": assistant["id"],
        "message": "Сколько идёт доставка?",
        "external_user_id": "avito-user-1",
    }

    await client.put(
        "/api/v1/admin/billing/settings",
        json={"request_price_minor": 100},
        headers=auth_headers(superadmin["token"]),
    )
    assert (
        await client.post("/api/v1/public/assistant/query", json=payload, headers=headers)
    ).status_code == 200
    assert await get_balance(client, superadmin, workspace["id"]) == 900

    await client.put(
        "/api/v1/admin/billing/settings",
        json={"request_price_minor": 200},
        headers=auth_headers(superadmin["token"]),
    )
    assert (
        await client.post("/api/v1/public/assistant/query", json=payload, headers=headers)
    ).status_code == 200
    assert await get_balance(client, superadmin, workspace["id"]) == 700

    async with session_factory() as session:
        amounts = [
            transaction.amount_minor
            for transaction in (
                await session.scalars(
                    select(BalanceTransaction)
                    .where(BalanceTransaction.kind == BalanceTransactionKind.CHARGE)
                    .order_by(BalanceTransaction.created_at.asc())
                )
            ).all()
        ]
    assert amounts == [-100, -200]


async def test_discount_promo_lowers_charge(
    client: AsyncClient,
    superadmin: dict,
    session_factory: async_sessionmaker[AsyncSession],
    billing_enforced,
) -> None:
    workspace, assistant = await setup_workspace(client, superadmin)
    await create_promo(
        client, superadmin, code="half", kind="discount", percent=50, discount_days=7
    )
    activated = await client.post(
        f"/api/v1/workspaces/{workspace['id']}/billing/promo-code",
        json={"code": "HALF"},
        headers=auth_headers(superadmin["token"]),
    )
    assert activated.status_code == 200, activated.text
    assert activated.json()["discount"]["percent"] == 50
    assert activated.json()["price_minor"] == 5
    await top_up_balance(client, superadmin["token"], workspace["id"], amount_minor=1000)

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
    assert response.status_code == 200, response.text
    assert await get_balance(client, superadmin, workspace["id"]) == 995

    async with session_factory() as session:
        charge = await session.scalar(
            select(BalanceTransaction).where(
                BalanceTransaction.kind == BalanceTransactionKind.CHARGE
            )
        )
    assert charge is not None
    assert charge.base_price_minor == 10
    assert charge.price_minor == 5
    assert charge.promo_code_id is not None


async def test_topup_with_bonus_promo(
    client: AsyncClient,
    superadmin: dict,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    workspace, _ = await setup_workspace(client, superadmin)
    await create_promo(client, superadmin, code="bonus50", kind="bonus", percent=50)

    result = await top_up_balance(
        client,
        superadmin["token"],
        workspace["id"],
        amount_minor=1000,
        promo_code="BONUS50",
    )
    assert result["credited_minor"] == 1500
    assert result["bonus_minor"] == 500
    assert result["balance_minor"] == 1500
    assert result["promo_code"] == "BONUS50"

    async with session_factory() as session:
        kinds = [
            (transaction.kind, transaction.amount_minor)
            for transaction in (
                await session.scalars(
                    select(BalanceTransaction).order_by(BalanceTransaction.created_at.asc())
                )
            ).all()
        ]
    assert kinds == [
        (BalanceTransactionKind.TOPUP, 1000),
        (BalanceTransactionKind.BONUS, 500),
    ]


async def test_unknown_promo_code_does_not_change_balance(
    client: AsyncClient, superadmin: dict
) -> None:
    workspace, _ = await setup_workspace(client, superadmin)

    response = await client.post(
        f"/api/v1/admin/accounts/{workspace['id']}/balance",
        json={"amount_minor": 1000, "promo_code": "NOPE"},
        headers=auth_headers(superadmin["token"]),
    )
    assert response.status_code == 400, response.text
    assert response.json()["error"]["code"] == "promo_code_invalid"
    assert await get_balance(client, superadmin, workspace["id"]) == 0


async def test_bonus_promo_cannot_be_activated_as_discount(
    client: AsyncClient, superadmin: dict
) -> None:
    workspace, _ = await setup_workspace(client, superadmin)
    await create_promo(client, superadmin, code="bonus10", kind="bonus", percent=10)

    response = await client.post(
        f"/api/v1/workspaces/{workspace['id']}/billing/promo-code",
        json={"code": "BONUS10"},
        headers=auth_headers(superadmin["token"]),
    )
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "promo_code_invalid"


async def test_promo_crud(client: AsyncClient, superadmin: dict) -> None:
    created = await create_promo(client, superadmin, code="start", kind="discount", percent=20)
    assert created["code"] == "START"
    assert created["is_active"] is True

    duplicate = await client.post(
        "/api/v1/admin/promo-codes",
        json={"code": "START", "kind": "bonus", "percent": 5},
        headers=auth_headers(superadmin["token"]),
    )
    assert duplicate.status_code == 409

    updated = await client.patch(
        f"/api/v1/admin/promo-codes/{created['id']}",
        json={"percent": 30, "is_active": False},
        headers=auth_headers(superadmin["token"]),
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["percent"] == 30
    assert updated.json()["is_active"] is False

    listed = await client.get(
        "/api/v1/admin/promo-codes", headers=auth_headers(superadmin["token"])
    )
    assert [item["code"] for item in listed.json()] == ["START"]

    deleted = await client.delete(
        f"/api/v1/admin/promo-codes/{created['id']}",
        headers=auth_headers(superadmin["token"]),
    )
    assert deleted.status_code == 204
    listed = await client.get(
        "/api/v1/admin/promo-codes", headers=auth_headers(superadmin["token"])
    )
    assert listed.json() == []


async def test_promo_codes_list_pagination(client: AsyncClient, superadmin: dict) -> None:
    first = await create_promo(client, superadmin, code="first", kind="discount", percent=10)
    second = await create_promo(client, superadmin, code="second", kind="bonus", percent=5)
    base = "/api/v1/admin/promo-codes"

    page = await client.get(
        base, params={"page": 1, "page_size": 1}, headers=auth_headers(superadmin["token"])
    )
    assert page.status_code == 200, page.text
    assert len(page.json()) == 1

    next_page = await client.get(
        base, params={"page": 2, "page_size": 1}, headers=auth_headers(superadmin["token"])
    )
    assert len(next_page.json()) == 1
    assert {page.json()[0]["id"], next_page.json()[0]["id"]} == {first["id"], second["id"]}

    empty = await client.get(
        base, params={"page": 3, "page_size": 1}, headers=auth_headers(superadmin["token"])
    )
    assert empty.json() == []

    too_big = await client.get(
        base, params={"page_size": 201}, headers=auth_headers(superadmin["token"])
    )
    assert too_big.status_code == 422


async def test_accounts_list_shows_balance(client: AsyncClient, superadmin: dict) -> None:
    workspace, _ = await setup_workspace(client, superadmin, name="Аккаунт с балансом")
    await top_up_balance(client, superadmin["token"], workspace["id"], amount_minor=500)

    response = await client.get(
        "/api/v1/admin/accounts",
        params={"search": workspace["slug"]},
        headers=auth_headers(superadmin["token"]),
    )
    assert response.status_code == 200, response.text
    [account] = response.json()
    assert account["workspace_id"] == workspace["id"]
    assert account["balance_minor"] == 500
    assert account["owner_email"] == superadmin["email"]


async def make_update(update_id: int, text: str = "Сколько идёт доставка?") -> dict:
    return {
        "update_id": update_id,
        "message": {
            "message_id": update_id,
            "from": {"id": CHAT_ID, "is_bot": False, "first_name": "Клиент"},
            "chat": {"id": CHAT_ID, "type": "private"},
            "date": 1,
            "text": text,
        },
    }


async def post_update(client: AsyncClient, assistant_id: str, secret: str, update: dict):
    return await client.post(
        f"/api/v1/telegram/webhook/{assistant_id}",
        json=update,
        headers={SECRET_HEADER: secret},
    )


async def webhook_secret(session_factory, assistant_id: str) -> str:
    async with session_factory() as session:
        stored = await session.get(Assistant, UUID(assistant_id))
        assert stored is not None
        return stored.webhook_secret


async def test_telegram_answers_are_charged(
    client: AsyncClient,
    superadmin: dict,
    session_factory: async_sessionmaker[AsyncSession],
    telegram,
    chat,
    billing_enforced,
) -> None:
    workspace, assistant = await setup_workspace(client, superadmin, bot_token=VALID_BOT_TOKEN)
    await top_up_balance(client, superadmin["token"], workspace["id"], amount_minor=100)
    secret = await webhook_secret(session_factory, assistant["id"])

    response = await post_update(client, assistant["id"], secret, await make_update(1))

    assert response.status_code == 200, response.text
    assert telegram.messages_to(CHAT_ID) == [chat.answer]
    assert await get_balance(client, superadmin, workspace["id"]) == 90
    async with session_factory() as session:
        log = await session.scalar(select(RequestLog))
    assert log is not None
    assert log.channel == Channel.TELEGRAM
    assert log.status == RequestStatus.SUCCEEDED
    assert log.charged_minor == 10


async def test_telegram_zero_balance_blocks_answer_and_notifies_owner_once(
    client: AsyncClient,
    superadmin: dict,
    session_factory: async_sessionmaker[AsyncSession],
    telegram,
    chat,
    billing_enforced,
) -> None:
    _, assistant = await setup_workspace(client, superadmin, bot_token=VALID_BOT_TOKEN)
    async with session_factory() as session:
        stored = await session.get(Assistant, UUID(assistant["id"]))
        assert stored is not None
        stored.admin_ids = [ADMIN_ID]
        await session.commit()
        secret = stored.webhook_secret

    first = await post_update(client, assistant["id"], secret, await make_update(1))
    second = await post_update(client, assistant["id"], secret, await make_update(2))

    assert first.status_code == 200
    assert second.status_code == 200
    assert chat.messages == []
    assert len(telegram.messages_to(CHAT_ID)) == 2
    assert telegram.messages_to(CHAT_ID)[0] != chat.answer
    notifications = [text for text in telegram.messages_to(ADMIN_ID) if NO_FUNDS_MARKER in text]
    assert len(notifications) == 1
    async with session_factory() as session:
        charged = list(
            (
                await session.scalars(
                    select(BalanceTransaction).where(
                        BalanceTransaction.kind == BalanceTransactionKind.CHARGE
                    )
                )
            ).all()
        )
    assert charged == []
