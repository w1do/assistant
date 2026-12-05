"""Rate limit и ретраи Telegram-клиента."""

import asyncio
from uuid import uuid4

import httpx
import pytest
from httpx import AsyncClient

from app.core.config import get_settings
from app.core.errors import InvalidBotTokenError
from app.modules.telegram.client import TelegramClient
from tests.conftest import (
    DEFAULT_PASSWORD,
    auth_headers,
    create_workspace,
    invite_member,
    register_and_login,
    register_user,
)


async def test_login_rate_limited(client: AsyncClient, monkeypatch) -> None:
    await register_user(client, email="rate@example.com")
    monkeypatch.setenv("RATE_LIMIT_REQUESTS", "2")
    get_settings.cache_clear()
    payload = {
        "email": "rate@example.com",
        "password": DEFAULT_PASSWORD,
        "remember_me": False,
    }
    assert (await client.post("/api/v1/auth/login", json=payload)).status_code == 200
    assert (await client.post("/api/v1/auth/login", json=payload)).status_code == 200
    limited = await client.post("/api/v1/auth/login", json=payload)
    assert limited.status_code == 429
    assert limited.json()["error"]["code"] == "rate_limited"
    assert limited.json()["error"]["details"]["retry_after"] == 60


async def test_public_invite_rate_limited(
    client: AsyncClient, superadmin: dict, monkeypatch
) -> None:
    workspace = await create_workspace(client, superadmin["token"], "Лимит")
    invite = await invite_member(
        client,
        owner_token=superadmin["token"],
        workspace_id=workspace["id"],
        email="rate-invite@example.com",
        role="editor",
    )
    monkeypatch.setenv("RATE_LIMIT_REQUESTS", "2")
    get_settings.cache_clear()
    url = f"/api/v1/invites/{invite['token']}"
    assert (await client.get(url)).status_code == 200
    assert (await client.get(url)).status_code == 200
    limited = await client.get(url)
    assert limited.status_code == 429
    assert limited.json()["error"]["code"] == "rate_limited"


async def test_telegram_client_retries_429(monkeypatch) -> None:
    calls: list[httpx.Request] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        if len(calls) == 1:
            return httpx.Response(
                429,
                json={
                    "ok": False,
                    "description": "Too Many Requests: retry after 0",
                    "parameters": {"retry_after": 0},
                },
            )
        return httpx.Response(200, json={"ok": True, "result": True})

    async def no_sleep(seconds: float) -> None:
        return None

    monkeypatch.setattr(asyncio, "sleep", no_sleep)
    http_client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    try:
        client = TelegramClient(
            "123456:TEST_TOKEN", base_url="https://tg.test", http_client=http_client
        )
        assert await client.delete_webhook() is True
    finally:
        await http_client.aclose()
    assert len(calls) == 2


async def test_telegram_client_retries_5xx(monkeypatch) -> None:
    calls: list[httpx.Request] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        if len(calls) == 1:
            return httpx.Response(500, json={"ok": False, "description": "Internal"})
        return httpx.Response(200, json={"ok": True, "result": True})

    async def no_sleep(seconds: float) -> None:
        return None

    monkeypatch.setattr(asyncio, "sleep", no_sleep)
    http_client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    try:
        client = TelegramClient(
            "123456:TEST_TOKEN", base_url="https://tg.test", http_client=http_client
        )
        assert await client.send_chat_action(1, "typing") is True
    finally:
        await http_client.aclose()
    assert len(calls) == 2


async def test_telegram_token_not_leaked_in_errors() -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"ok": False, "description": "Unauthorized"})

    http_client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    try:
        client = TelegramClient(
            "987654:SECRET_TOKEN", base_url="https://tg.test", http_client=http_client
        )
        with pytest.raises(InvalidBotTokenError) as error:
            await client.get_me()
    finally:
        await http_client.aclose()
    assert "987654:SECRET_TOKEN" not in str(error.value)
    assert "987654:SECRET_TOKEN" not in error.value.message


async def test_validate_new_bot_token_workspace_level(
    client: AsyncClient, superadmin: dict, telegram
) -> None:
    workspace = await create_workspace(client, superadmin["token"], "Мастер")
    url = f"/api/v1/workspaces/{workspace['id']}/assistants/validate-token"
    token = "555000:WIZARD_TOKEN"

    fresh = await client.post(
        url, json={"bot_token": token}, headers=auth_headers(superadmin["token"])
    )
    assert fresh.status_code == 200, fresh.text
    assert fresh.json()["ok"] is True
    assert fresh.json()["bot_id"] == telegram.bot_id_for(token)

    invalid = await client.post(
        url, json={"bot_token": "bad-token-12345"}, headers=auth_headers(superadmin["token"])
    )
    assert invalid.status_code == 200
    assert invalid.json()["ok"] is False
    assert invalid.json()["error"]

    created = await client.post(
        f"/api/v1/workspaces/{workspace['id']}/assistants",
        json={"name": "Уже привязан", "bot_token": token},
        headers=auth_headers(superadmin["token"]),
    )
    assert created.status_code == 201, created.text

    conflict = await client.post(
        url, json={"bot_token": token}, headers=auth_headers(superadmin["token"])
    )
    assert conflict.status_code == 200
    assert conflict.json()["ok"] is False
    assert "уже привязан" in conflict.json()["error"]


async def test_validate_new_bot_token_requires_admin(client: AsyncClient, superadmin: dict) -> None:
    editor = await register_and_login(client, email="wizard-editor@example.com")
    workspace = await create_workspace(client, superadmin["token"], "Права мастера")
    from tests.conftest import add_member

    await add_member(
        client,
        owner_token=superadmin["token"],
        workspace_id=workspace["id"],
        user=editor,
        role="editor",
    )
    response = await client.post(
        f"/api/v1/workspaces/{workspace['id']}/assistants/validate-token",
        json={"bot_token": "555000:WIZARD_TOKEN"},
        headers=auth_headers(editor["token"]),
    )
    assert response.status_code == 403


async def test_validate_new_bot_token_rate_limited(
    client: AsyncClient, superadmin: dict, monkeypatch
) -> None:
    workspace = await create_workspace(client, superadmin["token"], "Лимит мастера")
    url = f"/api/v1/workspaces/{workspace['id']}/assistants/validate-token"
    monkeypatch.setenv("RATE_LIMIT_REQUESTS", "1")
    get_settings.cache_clear()
    first = await client.post(
        url, json={"bot_token": "555000:WIZARD_TOKEN"}, headers=auth_headers(superadmin["token"])
    )
    assert first.status_code == 200
    second = await client.post(
        url, json={"bot_token": "555000:WIZARD_TOKEN"}, headers=auth_headers(superadmin["token"])
    )
    assert second.status_code == 429
    assert second.json()["error"]["code"] == "rate_limited"


async def test_unknown_invite_token_is_404(client: AsyncClient) -> None:
    response = await client.get(f"/api/v1/invites/{uuid4()}")
    assert response.status_code == 404
