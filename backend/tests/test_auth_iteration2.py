"""Итерация 2: сид superadmin, подтверждение email, публичная карточка приглашения."""

from datetime import timedelta
from uuid import UUID

from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.cli import seed_superadmin
from app.core.config import get_settings
from app.modules.auth.models import EmailConfirmationToken
from app.modules.users.models import User
from app.modules.workspaces.models import Invite
from app.shared.time import utcnow
from tests.conftest import (
    DEFAULT_PASSWORD,
    auth_headers,
    create_workspace,
    extract_token_from_link,
    invite_member,
    register_and_login,
    register_user,
)


async def test_seed_superadmin_is_idempotent(
    session_factory: async_sessionmaker[AsyncSession], monkeypatch
) -> None:
    monkeypatch.setenv("SUPERADMIN_EMAIL", "seed@example.com")
    monkeypatch.setenv("SUPERADMIN_PASSWORD", "seed-password-123")
    monkeypatch.setattr("app.cli.get_sessionmaker", lambda: session_factory)
    get_settings.cache_clear()

    assert await seed_superadmin() == 0
    assert await seed_superadmin() == 0

    async with session_factory() as session:
        users = list((await session.scalars(select(User))).all())
    assert len(users) == 1
    assert users[0].email == "seed@example.com"
    assert users[0].is_superadmin is True
    assert users[0].is_email_confirmed is True


async def test_seed_superadmin_requires_credentials(monkeypatch) -> None:
    monkeypatch.delenv("SUPERADMIN_EMAIL", raising=False)
    monkeypatch.delenv("SUPERADMIN_PASSWORD", raising=False)
    get_settings.cache_clear()
    assert await seed_superadmin() == 1


async def test_register_sends_confirmation_and_confirm_works(
    client: AsyncClient, email_outbox
) -> None:
    await register_and_login(client, email="super@example.com")
    await register_user(client, email="confirm@example.com")
    assert "Подтвердите email" == email_outbox.last_subject()
    token = extract_token_from_link(email_outbox.last_body(), "/confirm-email")

    response = await client.post("/api/v1/auth/confirm-email", json={"token": token})
    assert response.status_code == 200, response.text
    assert response.json() == {"email": "confirm@example.com", "is_email_confirmed": True}

    login = await client.post(
        "/api/v1/auth/login",
        json={
            "email": "confirm@example.com",
            "password": DEFAULT_PASSWORD,
            "remember_me": False,
        },
    )
    assert login.status_code == 200, login.text
    me = await client.get("/api/v1/auth/me", headers=auth_headers(login.json()["access_token"]))
    assert me.json()["is_email_confirmed"] is True

    repeated = await client.post("/api/v1/auth/confirm-email", json={"token": token})
    assert repeated.status_code == 409
    assert repeated.json()["error"]["code"] == "conflict"


async def test_confirm_email_expired_and_unknown(
    client: AsyncClient,
    email_outbox,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    await register_and_login(client, email="super@example.com")
    await register_user(client, email="late@example.com")
    token = extract_token_from_link(email_outbox.last_body(), "/confirm-email")
    async with session_factory() as session:
        record = await session.scalar(
            select(EmailConfirmationToken).where(
                EmailConfirmationToken.used_at.is_(None),
            )
        )
        assert record is not None
        record.expires_at = utcnow() - timedelta(minutes=1)
        await session.commit()

    expired = await client.post("/api/v1/auth/confirm-email", json={"token": token})
    assert expired.status_code == 400
    assert expired.json()["error"]["code"] == "bad_request"

    unknown = await client.post("/api/v1/auth/confirm-email", json={"token": "unknown-token-value"})
    assert unknown.status_code == 404
    assert unknown.json()["error"]["code"] == "not_found"


async def test_resend_confirmation_rotates_token(client: AsyncClient, email_outbox) -> None:
    await register_and_login(client, email="super@example.com")
    await register_user(client, email="resend@example.com")
    first_token = extract_token_from_link(email_outbox.last_body(), "/confirm-email")

    response = await client.post(
        "/api/v1/auth/resend-confirmation", json={"email": "resend@example.com"}
    )
    assert response.status_code == 200, response.text
    assert response.json() == {"status": "sent", "email": "resend@example.com"}
    second_token = extract_token_from_link(email_outbox.last_body(), "/confirm-email")
    assert second_token != first_token

    stale = await client.post("/api/v1/auth/confirm-email", json={"token": first_token})
    assert stale.status_code == 409

    confirmed = await client.post("/api/v1/auth/confirm-email", json={"token": second_token})
    assert confirmed.status_code == 200

    sent_count = len(email_outbox.messages)
    repeated = await client.post(
        "/api/v1/auth/resend-confirmation", json={"email": "resend@example.com"}
    )
    assert repeated.status_code == 200
    assert repeated.json() == {"status": "sent", "email": "resend@example.com"}
    assert len(email_outbox.messages) == sent_count


async def test_public_invite_card(client: AsyncClient, superadmin: dict) -> None:
    workspace = await create_workspace(client, superadmin["token"], "Публичное приглашение")
    invite = await invite_member(
        client,
        owner_token=superadmin["token"],
        workspace_id=workspace["id"],
        email="guest@example.com",
        role="editor",
    )

    response = await client.get(f"/api/v1/invites/{invite['token']}")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["workspace_name"] == "Публичное приглашение"
    assert body["email"] == "guest@example.com"
    assert body["role"] == "editor"
    assert body["status"] == "pending"

    missing = await client.get("/api/v1/invites/unknown-invite-token")
    assert missing.status_code == 404


async def test_public_invite_status_transitions(
    client: AsyncClient,
    superadmin: dict,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    invitee = await register_and_login(client, email="invited-public@example.com")
    workspace = await create_workspace(client, superadmin["token"], "Статусы")
    invite = await invite_member(
        client,
        owner_token=superadmin["token"],
        workspace_id=workspace["id"],
        email="invited-public@example.com",
        role="admin",
    )
    accepted = await client.post(
        f"/api/v1/invites/{invite['token']}/accept",
        headers=auth_headers(invitee["token"]),
    )
    assert accepted.status_code == 200
    card = await client.get(f"/api/v1/invites/{invite['token']}")
    assert card.json()["status"] == "accepted"

    expired_invite = await invite_member(
        client,
        owner_token=superadmin["token"],
        workspace_id=workspace["id"],
        email="expired-public@example.com",
        role="editor",
    )
    async with session_factory() as session:
        record = await session.get(Invite, UUID(expired_invite["id"]))
        assert record is not None
        record.expires_at = utcnow() - timedelta(days=1)
        await session.commit()
    expired_card = await client.get(f"/api/v1/invites/{expired_invite['token']}")
    assert expired_card.json()["status"] == "expired"


async def test_invite_email_contains_link(
    client: AsyncClient, superadmin: dict, email_outbox
) -> None:
    workspace = await create_workspace(client, superadmin["token"], "Письмо-приглашение")
    invite = await invite_member(
        client,
        owner_token=superadmin["token"],
        workspace_id=workspace["id"],
        email="mail-invite@example.com",
        role="editor",
    )
    assert "Приглашение в Workspace" in email_outbox.last_subject()
    body = email_outbox.last_body()
    assert f"/invite/{invite['token']}" in body
    assert "Письмо-приглашение" in body
    assert email_outbox.messages


async def test_register_superadmin_does_not_send_email(client: AsyncClient, email_outbox) -> None:
    await register_user(client, email="first@example.com")
    assert email_outbox.messages == []
