"""Обязательное подтверждение email: вход, refresh, CurrentUser, приглашения и resend."""

from datetime import timedelta
from uuid import UUID

from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import get_settings
from app.core.security import create_access_token, hash_token
from app.modules.auth import repository as auth_repository
from app.modules.users import repository as users_repository
from app.shared.time import utcnow
from tests.conftest import (
    DEFAULT_PASSWORD,
    auth_headers,
    extract_token_from_link,
    register_and_login,
    register_user,
)


def _login_payload(email: str, password: str = DEFAULT_PASSWORD) -> dict:
    return {"email": email, "password": password, "remember_me": False}


async def test_unconfirmed_login_rejected_and_confirm_unlocks_login(
    client: AsyncClient, email_outbox
) -> None:
    await register_and_login(client, email="super@example.com")
    await register_user(client, email="unconfirmed@example.com")

    wrong = await client.post(
        "/api/v1/auth/login", json=_login_payload("unconfirmed@example.com", "wrong-password")
    )
    assert wrong.status_code == 401
    assert wrong.json()["error"]["code"] == "unauthenticated"

    denied = await client.post("/api/v1/auth/login", json=_login_payload("unconfirmed@example.com"))
    assert denied.status_code == 403, denied.text
    body = denied.json()["error"]
    assert body["code"] == "email_not_confirmed"
    assert body["message"] == "Подтвердите email, чтобы продолжить"
    assert "refresh_token" not in denied.headers.get("set-cookie", "")

    token = extract_token_from_link(email_outbox.last_body(), "/confirm-email")
    confirmed = await client.post("/api/v1/auth/confirm-email", json={"token": token})
    assert confirmed.status_code == 200, confirmed.text

    login = await client.post("/api/v1/auth/login", json=_login_payload("unconfirmed@example.com"))
    assert login.status_code == 200, login.text
    assert login.json()["user"]["is_email_confirmed"] is True


async def test_refresh_rejected_for_unconfirmed_user(
    client: AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
    email_outbox,
) -> None:
    await register_and_login(client, email="super@example.com")
    await register_user(client, email="legacy@example.com")
    raw_refresh = "legacy-refresh-token-for-unconfirmed-user"
    async with session_factory() as session:
        user = await users_repository.get_by_email(session, "legacy@example.com")
        assert user is not None
        await auth_repository.create_refresh_token(
            session,
            user_id=user.id,
            token_hash=hash_token(raw_refresh),
            remember=False,
            expires_at=utcnow() + timedelta(days=7),
        )
        await session.commit()

    client.cookies.clear()
    rejected = await client.post(
        "/api/v1/auth/refresh", headers={"Cookie": f"refresh_token={raw_refresh}"}
    )
    assert rejected.status_code == 403, rejected.text
    assert rejected.json()["error"]["code"] == "email_not_confirmed"
    assert "refresh_token" not in rejected.headers.get("set-cookie", "")

    token = extract_token_from_link(email_outbox.last_body(), "/confirm-email")
    confirmed = await client.post("/api/v1/auth/confirm-email", json={"token": token})
    assert confirmed.status_code == 200, confirmed.text

    refreshed = await client.post(
        "/api/v1/auth/refresh", headers={"Cookie": f"refresh_token={raw_refresh}"}
    )
    assert refreshed.status_code == 200, refreshed.text
    assert refreshed.json()["access_token"]


async def test_current_user_rejects_unconfirmed_access_token(
    client: AsyncClient, email_outbox
) -> None:
    await register_and_login(client, email="super@example.com")
    registered = await register_user(client, email="token@example.com")
    access_token, _ = create_access_token(UUID(registered["id"]))
    headers = auth_headers(access_token)

    me = await client.get("/api/v1/auth/me", headers=headers)
    assert me.status_code == 403
    assert me.json()["error"]["code"] == "email_not_confirmed"

    workspaces = await client.get("/api/v1/workspaces", headers=headers)
    assert workspaces.status_code == 403
    assert workspaces.json()["error"]["code"] == "email_not_confirmed"

    token = extract_token_from_link(email_outbox.last_body(), "/confirm-email")
    confirmed = await client.post("/api/v1/auth/confirm-email", json={"token": token})
    assert confirmed.status_code == 200, confirmed.text

    unlocked = await client.get("/api/v1/auth/me", headers=headers)
    assert unlocked.status_code == 200, unlocked.text


async def test_resend_confirmation_public_does_not_reveal_users(
    client: AsyncClient, email_outbox
) -> None:
    await register_and_login(client, email="super@example.com")
    await register_user(client, email="pending@example.com")
    assert len(email_outbox.messages) == 1

    sent = await client.post(
        "/api/v1/auth/resend-confirmation", json={"email": "pending@example.com"}
    )
    assert sent.status_code == 200, sent.text
    assert sent.json() == {"status": "sent", "email": "pending@example.com"}
    assert len(email_outbox.messages) == 2
    token = extract_token_from_link(email_outbox.last_body(), "/confirm-email")

    unknown = await client.post(
        "/api/v1/auth/resend-confirmation", json={"email": "unknown@example.com"}
    )
    assert unknown.status_code == 200
    assert unknown.json() == {"status": "sent", "email": "unknown@example.com"}
    assert len(email_outbox.messages) == 2

    confirmed = await client.post("/api/v1/auth/confirm-email", json={"token": token})
    assert confirmed.status_code == 200, confirmed.text

    for email in ("pending@example.com", "super@example.com"):
        repeated = await client.post("/api/v1/auth/resend-confirmation", json={"email": email})
        assert repeated.status_code == 200
        assert repeated.json() == {"status": "sent", "email": email}
    assert len(email_outbox.messages) == 2

    invalid = await client.post("/api/v1/auth/resend-confirmation", json={"email": "not-an-email"})
    assert invalid.status_code == 422
    assert invalid.json()["error"]["code"] == "validation_failed"


async def test_resend_confirmation_rate_limited(client: AsyncClient, monkeypatch) -> None:
    monkeypatch.setenv("RATE_LIMIT_REQUESTS", "2")
    get_settings.cache_clear()
    payload = {"email": "nobody@example.com"}

    assert (await client.post("/api/v1/auth/resend-confirmation", json=payload)).status_code == 200
    assert (await client.post("/api/v1/auth/resend-confirmation", json=payload)).status_code == 200
    limited = await client.post("/api/v1/auth/resend-confirmation", json=payload)
    assert limited.status_code == 429
    assert limited.json()["error"]["code"] == "rate_limited"


async def test_first_user_is_confirmed_and_can_login(client: AsyncClient, email_outbox) -> None:
    user = await register_user(client, email="first@example.com")
    assert user["is_superadmin"] is True
    assert user["is_email_confirmed"] is True
    assert email_outbox.messages == []

    login = await client.post("/api/v1/auth/login", json=_login_payload("first@example.com"))
    assert login.status_code == 200, login.text
