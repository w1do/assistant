"""Rate limit и ретраи Telegram-клиента."""

import asyncio
import logging
from uuid import uuid4

import httpx
import pytest
from httpx import AsyncClient
from starlette.requests import Request

from app.core.config import get_settings
from app.core.errors import InvalidBotTokenError, TelegramError
from app.core.rate_limit import client_ip, resolve_client_ip
from app.modules.telegram.client import TelegramClient
from tests.conftest import (
    DEFAULT_PASSWORD,
    auth_headers,
    create_workspace,
    invite_member,
    register_and_login,
    register_user,
)


def test_client_ip_ignores_forwarded_for_from_untrusted_peer() -> None:
    assert resolve_client_ip("203.0.113.10", ["198.51.100.7"], ["10.0.0.0/8"]) == "203.0.113.10"
    assert resolve_client_ip("203.0.113.10", ["198.51.100.7"], []) == "203.0.113.10"


def test_client_ip_walks_trusted_proxy_chain_from_right() -> None:
    assert (
        resolve_client_ip(
            "10.0.0.2",
            ["1.2.3.4, 198.51.100.7, 10.0.0.3"],
            ["10.0.0.0/8"],
        )
        == "198.51.100.7"
    )


def test_client_ip_supports_multiple_forwarded_headers_and_spaces() -> None:
    assert (
        resolve_client_ip(
            "10.0.0.9",
            [" 198.51.100.9 , 10.0.0.1 ", "10.0.0.2"],
            ["10.0.0.0/8"],
        )
        == "198.51.100.9"
    )


def test_client_ip_ignores_invalid_forwarded_entries() -> None:
    assert resolve_client_ip("10.0.0.2", ["198.51.100.7, garbage"], ["10.0.0.0/8"]) == "10.0.0.2"
    assert resolve_client_ip("10.0.0.2", ["garbage, 10.0.0.3"], ["10.0.0.0/8"]) == "10.0.0.3"
    assert resolve_client_ip("10.0.0.2", ["10.0.0.3, 10.0.0.4"], ["10.0.0.0/8"]) == "10.0.0.3"
    assert resolve_client_ip(None, ["198.51.100.7"], ["10.0.0.0/8"]) == "unknown"
    assert resolve_client_ip("not-an-ip", ["198.51.100.7"], ["10.0.0.0/8"]) == "not-an-ip"


def test_client_ip_supports_ipv6() -> None:
    assert (
        resolve_client_ip(
            "2001:db8::1",
            ["198.51.100.7, 2001:db8::2, 2001:0db8:0:0::9"],
            ["2001:db8::/32"],
        )
        == "198.51.100.7"
    )
    assert (
        resolve_client_ip(
            "2001:db8::1",
            ["2001:db8:1::7, 2001:0db8:0:0::2"],
            ["2001:db8::/32"],
        )
        == "2001:db8:1::7"
    )


def test_client_ip_http_request_ignores_real_ip(monkeypatch) -> None:
    monkeypatch.setenv("TRUSTED_PROXY_NETWORKS", "10.0.0.0/8")
    get_settings.cache_clear()
    forwarded = Request(
        {
            "type": "http",
            "headers": [
                (b"x-forwarded-for", b"198.51.100.7, 10.0.0.3"),
                (b"x-real-ip", b"203.0.113.99"),
            ],
            "client": ("10.0.0.2", 1234),
        }
    )
    untrusted = Request(
        {
            "type": "http",
            "headers": [
                (b"x-forwarded-for", b"198.51.100.7"),
                (b"x-real-ip", b"203.0.113.99"),
            ],
            "client": ("203.0.113.10", 1234),
        }
    )
    assert client_ip(forwarded) == "198.51.100.7"
    assert client_ip(untrusted) == "203.0.113.10"
    get_settings.cache_clear()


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


async def test_refresh_rate_limited(client: AsyncClient, monkeypatch) -> None:
    await register_user(client, email="refresh-rate@example.com")
    login = await client.post(
        "/api/v1/auth/login",
        json={
            "email": "refresh-rate@example.com",
            "password": DEFAULT_PASSWORD,
            "remember_me": False,
        },
    )
    assert login.status_code == 200, login.text
    monkeypatch.setenv("RATE_LIMIT_REQUESTS", "1")
    get_settings.cache_clear()

    first = await client.post("/api/v1/auth/refresh")
    assert first.status_code == 200, first.text
    limited = await client.post("/api/v1/auth/refresh")
    assert limited.status_code == 429, limited.text
    assert limited.json()["error"]["code"] == "rate_limited"
    assert limited.json()["error"]["details"] == {"retry_after": 60, "limit": 1}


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


async def test_telegram_client_network_errors_backoff_with_jitter(monkeypatch) -> None:
    sleeps: list[float] = []

    async def fake_sleep(seconds: float) -> None:
        sleeps.append(seconds)

    jitter_calls: list[tuple[float, float]] = []

    def fake_uniform(low: float, high: float) -> float:
        jitter_calls.append((low, high))
        return 0.0

    monkeypatch.setattr(asyncio, "sleep", fake_sleep)
    monkeypatch.setattr("app.modules.telegram.client.random.uniform", fake_uniform)
    calls: list[httpx.Request] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        if len(calls) <= 2:
            raise httpx.ConnectError("connection failed")
        return httpx.Response(200, json={"ok": True, "result": True})

    http_client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    try:
        client = TelegramClient(
            "123456:TEST_TOKEN", base_url="https://tg.test", http_client=http_client
        )
        assert await client.delete_webhook() is True
    finally:
        await http_client.aclose()
    assert len(calls) == 3
    assert sleeps == [1.0, 2.0]
    assert jitter_calls == [(0.0, 0.5), (0.0, 1.0)]


async def test_telegram_client_respects_retry_after(monkeypatch) -> None:
    sleeps: list[float] = []

    async def fake_sleep(seconds: float) -> None:
        sleeps.append(seconds)

    monkeypatch.setattr(asyncio, "sleep", fake_sleep)
    calls: list[httpx.Request] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        if len(calls) == 1:
            return httpx.Response(
                429,
                json={
                    "ok": False,
                    "description": "Too Many Requests: retry after 7",
                    "parameters": {"retry_after": 7},
                },
            )
        return httpx.Response(200, json={"ok": True, "result": True})

    http_client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    try:
        client = TelegramClient(
            "123456:TEST_TOKEN", base_url="https://tg.test", http_client=http_client
        )
        assert await client.delete_webhook() is True
    finally:
        await http_client.aclose()
    assert len(calls) == 2
    assert sleeps == [7.0]


async def test_telegram_client_does_not_wait_retry_after_over_cap(monkeypatch) -> None:
    sleeps: list[float] = []

    async def fake_sleep(seconds: float) -> None:
        sleeps.append(seconds)

    monkeypatch.setattr(asyncio, "sleep", fake_sleep)
    calls: list[httpx.Request] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(
            429,
            json={
                "ok": False,
                "description": "Too Many Requests: retry after 120",
                "parameters": {"retry_after": 120},
            },
        )

    http_client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    try:
        client = TelegramClient(
            "123456:TEST_TOKEN", base_url="https://tg.test", http_client=http_client
        )
        with pytest.raises(TelegramError) as error:
            await client.delete_webhook()
    finally:
        await http_client.aclose()
    assert len(calls) == 1
    assert sleeps == []
    assert "Too Many Requests" in error.value.message


async def test_telegram_network_error_hides_token(monkeypatch, caplog) -> None:
    token = "987654:SECRET_TOKEN"
    sleeps: list[float] = []

    async def fake_sleep(seconds: float) -> None:
        sleeps.append(seconds)

    monkeypatch.setattr(asyncio, "sleep", fake_sleep)

    async def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError(f"cannot connect to {request.url}")

    http_client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    try:
        client = TelegramClient(token, base_url="https://tg.test", http_client=http_client)
        with caplog.at_level(logging.WARNING, logger="app.modules.telegram.client"):
            with pytest.raises(TelegramError) as error:
                await client.delete_webhook()
    finally:
        await http_client.aclose()
    assert len(sleeps) == 2
    assert token not in str(error.value)
    assert token not in error.value.message
    assert error.value.__cause__ is None
    assert token not in caplog.text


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
