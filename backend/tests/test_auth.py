"""Аутентификация: регистрация, вход, refresh-ротация, выход, /me."""

from datetime import timedelta

from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.security import hash_token
from app.modules.auth.models import RefreshToken
from app.shared.time import ensure_utc, utcnow
from tests.conftest import (
    DEFAULT_PASSWORD,
    add_member,
    auth_headers,
    create_workspace,
    register_and_login,
    register_user,
)


def _set_cookie_header(response) -> str:
    return response.headers["set-cookie"].lower()


async def test_register_success(client: AsyncClient) -> None:
    response = await client.post(
        "/api/v1/auth/register",
        json={
            "email": "First@Example.com",
            "password": DEFAULT_PASSWORD,
            "full_name": "Первый",
        },
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert set(body) == {"id", "email", "full_name", "is_superadmin", "is_email_confirmed"}
    assert body["email"] == "first@example.com"
    assert body["full_name"] == "Первый"
    assert body["is_superadmin"] is True
    assert body["is_email_confirmed"] is True


async def test_register_second_user_is_not_superadmin(client: AsyncClient) -> None:
    await register_user(client, email="super@example.com")
    body = await register_user(client, email="user@example.com")
    assert body["is_superadmin"] is False
    assert body["is_email_confirmed"] is False


async def test_register_duplicate_email(client: AsyncClient) -> None:
    await register_user(client, email="dup@example.com")
    response = await client.post(
        "/api/v1/auth/register",
        json={
            "email": "DUP@example.com",
            "password": DEFAULT_PASSWORD,
            "full_name": "Дубль",
        },
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "conflict"


async def test_register_short_password(client: AsyncClient) -> None:
    response = await client.post(
        "/api/v1/auth/register",
        json={"email": "short@example.com", "password": "1234567", "full_name": "Короткий"},
    )
    assert response.status_code == 422
    body = response.json()
    assert body["error"]["code"] == "validation_failed"
    assert body["error"]["details"]


async def test_login_success(client: AsyncClient) -> None:
    await register_user(client, email="login@example.com")
    response = await client.post(
        "/api/v1/auth/login",
        json={"email": "login@example.com", "password": DEFAULT_PASSWORD, "remember_me": False},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["token_type"] == "bearer"
    assert body["expires_in"] == 15 * 60
    assert body["access_token"]
    assert body["user"]["email"] == "login@example.com"


async def test_login_invalid_credentials_share_message(client: AsyncClient) -> None:
    await register_user(client, email="known@example.com")
    wrong_password = await client.post(
        "/api/v1/auth/login",
        json={"email": "known@example.com", "password": "wrong-password", "remember_me": False},
    )
    unknown_email = await client.post(
        "/api/v1/auth/login",
        json={"email": "unknown@example.com", "password": "wrong-password", "remember_me": False},
    )
    assert wrong_password.status_code == 401
    assert unknown_email.status_code == 401
    assert wrong_password.json()["error"]["code"] == "unauthenticated"
    assert wrong_password.json()["error"]["message"] == unknown_email.json()["error"]["message"]


async def test_login_remember_me_sets_long_lived_http_only_cookie(
    client: AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    await register_user(client, email="remember@example.com")
    response = await client.post(
        "/api/v1/auth/login",
        json={
            "email": "remember@example.com",
            "password": DEFAULT_PASSWORD,
            "remember_me": True,
        },
    )
    assert response.status_code == 200
    cookie = _set_cookie_header(response)
    assert "refresh_token=" in cookie
    assert "httponly" in cookie
    assert "path=/api/v1/auth" in cookie
    assert "samesite=lax" in cookie
    assert "max-age=31536000" in cookie

    raw_token = client.cookies.get("refresh_token")
    async with session_factory() as session:
        records = list((await session.scalars(select(RefreshToken))).all())
    assert len(records) == 1
    record = records[0]
    assert record.remember is True
    assert record.token_hash == hash_token(raw_token)
    lifetime = ensure_utc(record.expires_at) - utcnow()
    assert timedelta(days=364) < lifetime <= timedelta(days=365)


async def test_login_without_remember_uses_week_ttl(
    client: AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    await register_user(client, email="week@example.com")
    response = await client.post(
        "/api/v1/auth/login",
        json={"email": "week@example.com", "password": DEFAULT_PASSWORD, "remember_me": False},
    )
    assert "max-age=604800" in _set_cookie_header(response)
    async with session_factory() as session:
        record = (await session.scalars(select(RefreshToken))).one()
    assert record.remember is False
    lifetime = ensure_utc(record.expires_at) - utcnow()
    assert timedelta(days=6) < lifetime <= timedelta(days=7)


async def test_refresh_rotates_token(
    client: AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    await register_user(client, email="rotate@example.com")
    login = await client.post(
        "/api/v1/auth/login",
        json={"email": "rotate@example.com", "password": DEFAULT_PASSWORD, "remember_me": False},
    )
    old_token = client.cookies.get("refresh_token")
    assert old_token
    assert login.json()["access_token"]

    refreshed = await client.post("/api/v1/auth/refresh")
    assert refreshed.status_code == 200, refreshed.text
    new_token = client.cookies.get("refresh_token")
    assert new_token and new_token != old_token
    assert refreshed.json()["access_token"]

    async with session_factory() as session:
        records = {
            record.token_hash: record
            for record in (await session.scalars(select(RefreshToken))).all()
        }
    assert len(records) == 2
    assert records[hash_token(old_token)].revoked_at is not None
    assert records[hash_token(new_token)].revoked_at is None

    client.cookies.clear()
    replay = await client.post(
        "/api/v1/auth/refresh",
        headers={"Cookie": f"refresh_token={old_token}"},
    )
    assert replay.status_code == 401
    assert replay.json()["error"]["code"] == "invalid_refresh_token"


async def test_refresh_without_cookie_is_rejected(client: AsyncClient) -> None:
    response = await client.post("/api/v1/auth/refresh")
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "invalid_refresh_token"


async def test_logout_revokes_and_clears_cookie(
    client: AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    await register_user(client, email="logout@example.com")
    await client.post(
        "/api/v1/auth/login",
        json={"email": "logout@example.com", "password": DEFAULT_PASSWORD, "remember_me": True},
    )
    raw_token = client.cookies.get("refresh_token")
    assert raw_token

    response = await client.post("/api/v1/auth/logout")
    assert response.status_code == 204
    assert "max-age=0" in _set_cookie_header(response)

    async with session_factory() as session:
        record = (await session.scalars(select(RefreshToken))).one()
    assert record.token_hash == hash_token(raw_token)
    assert record.revoked_at is not None

    client.cookies.clear()
    replay = await client.post(
        "/api/v1/auth/refresh",
        headers={"Cookie": f"refresh_token={raw_token}"},
    )
    assert replay.status_code == 401


async def test_me_requires_bearer(client: AsyncClient) -> None:
    response = await client.get("/api/v1/auth/me")
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "unauthenticated"

    invalid = await client.get("/api/v1/auth/me", headers={"Authorization": "Bearer broken-token"})
    assert invalid.status_code == 401


async def test_me_returns_memberships(client: AsyncClient) -> None:
    superadmin = await register_and_login(client, email="super@example.com")
    user = await register_and_login(client, email="member@example.com")
    workspace = await create_workspace(client, superadmin["token"], "Клиент")
    await add_member(
        client,
        owner_token=superadmin["token"],
        workspace_id=workspace["id"],
        user=user,
        role="editor",
    )

    response = await client.get("/api/v1/auth/me", headers=auth_headers(user["token"]))
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["email"] == "member@example.com"
    assert body["is_superadmin"] is False
    assert body["memberships"] == [
        {"workspace_id": workspace["id"], "workspace_name": "Клиент", "role": "editor"}
    ]
