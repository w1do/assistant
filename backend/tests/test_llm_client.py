"""Повторы LLM-клиента при 429, 5xx и сетевых сбоях."""

import httpx
import pytest

from app.core.errors import LLMProviderError
from app.shared.llm.client import OpenCodeGoClient

BASE_URL = "https://llm.test/v1"
API_KEY = "test-key"
ANSWER = {"choices": [{"message": {"role": "assistant", "content": "ok"}}]}


def make_sleep_recorder(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    sleeps: list[float] = []

    async def fake_sleep(delay: float) -> None:
        sleeps.append(delay)

    monkeypatch.setattr("app.shared.llm.client.asyncio.sleep", fake_sleep)
    return sleeps


def make_transport(
    steps: list[httpx.Response | Exception],
    calls: list[httpx.Request],
) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        step = steps[min(len(calls) - 1, len(steps) - 1)]
        if isinstance(step, Exception):
            raise step
        return httpx.Response(
            step.status_code,
            headers=step.headers,
            content=step.content,
            request=request,
        )

    return httpx.MockTransport(handler)


async def test_retries_503_then_succeeds(monkeypatch: pytest.MonkeyPatch) -> None:
    sleeps = make_sleep_recorder(monkeypatch)
    calls: list[httpx.Request] = []
    transport = make_transport(
        [httpx.Response(503), httpx.Response(503), httpx.Response(200, json=ANSWER)],
        calls,
    )
    async with httpx.AsyncClient(transport=transport) as http_client:
        client = OpenCodeGoClient(base_url=BASE_URL, api_key=API_KEY, http_client=http_client)
        answer = await client.chat([{"role": "user", "content": "привет"}], model="model")

    assert answer == "ok"
    assert len(calls) == 3
    assert sleeps == [1.0, 3.0]


async def test_retries_429_with_retry_after(monkeypatch: pytest.MonkeyPatch) -> None:
    sleeps = make_sleep_recorder(monkeypatch)
    calls: list[httpx.Request] = []
    transport = make_transport(
        [httpx.Response(429, headers={"Retry-After": "7"}), httpx.Response(200, json=ANSWER)],
        calls,
    )
    async with httpx.AsyncClient(transport=transport) as http_client:
        client = OpenCodeGoClient(base_url=BASE_URL, api_key=API_KEY, http_client=http_client)
        answer = await client.chat([{"role": "user", "content": "привет"}], model="model")

    assert answer == "ok"
    assert len(calls) == 2
    assert sleeps == [7.0]


async def test_retry_after_is_capped(monkeypatch: pytest.MonkeyPatch) -> None:
    sleeps = make_sleep_recorder(monkeypatch)
    calls: list[httpx.Request] = []
    transport = make_transport(
        [
            httpx.Response(429, json={"error": {"retry_after": 120}}),
            httpx.Response(200, json=ANSWER),
        ],
        calls,
    )
    async with httpx.AsyncClient(transport=transport) as http_client:
        client = OpenCodeGoClient(base_url=BASE_URL, api_key=API_KEY, http_client=http_client)
        answer = await client.chat([{"role": "user", "content": "привет"}], model="model")

    assert answer == "ok"
    assert len(calls) == 2
    assert sleeps == [30.0]


async def test_does_not_retry_401(monkeypatch: pytest.MonkeyPatch) -> None:
    sleeps = make_sleep_recorder(monkeypatch)
    calls: list[httpx.Request] = []
    transport = make_transport([httpx.Response(401, json={"error": "unauthorized"})], calls)
    async with httpx.AsyncClient(transport=transport) as http_client:
        client = OpenCodeGoClient(base_url=BASE_URL, api_key=API_KEY, http_client=http_client)
        with pytest.raises(LLMProviderError, match="вернул ошибку 401"):
            await client.chat([{"role": "user", "content": "привет"}], model="model")

    assert len(calls) == 1
    assert sleeps == []


async def test_exhausted_503_raises_provider_error(monkeypatch: pytest.MonkeyPatch) -> None:
    sleeps = make_sleep_recorder(monkeypatch)
    calls: list[httpx.Request] = []
    transport = make_transport([httpx.Response(503)], calls)
    async with httpx.AsyncClient(transport=transport) as http_client:
        client = OpenCodeGoClient(base_url=BASE_URL, api_key=API_KEY, http_client=http_client)
        with pytest.raises(LLMProviderError) as exc_info:
            await client.chat([{"role": "user", "content": "привет"}], model="model")

    assert str(exc_info.value) == "LLM-провайдер вернул ошибку 503, попробуйте позже"
    assert len(calls) == 3
    assert sleeps == [1.0, 3.0]


async def test_retries_connect_error_then_succeeds(monkeypatch: pytest.MonkeyPatch) -> None:
    sleeps = make_sleep_recorder(monkeypatch)
    calls: list[httpx.Request] = []
    transport = make_transport(
        [
            httpx.ConnectError("boom"),
            httpx.ConnectError("boom"),
            httpx.Response(200, json=ANSWER),
        ],
        calls,
    )
    async with httpx.AsyncClient(transport=transport) as http_client:
        client = OpenCodeGoClient(base_url=BASE_URL, api_key=API_KEY, http_client=http_client)
        answer = await client.chat([{"role": "user", "content": "привет"}], model="model")

    assert answer == "ok"
    assert len(calls) == 3
    assert sleeps == [1.0, 3.0]


async def test_connect_error_exhausts_attempts(monkeypatch: pytest.MonkeyPatch) -> None:
    sleeps = make_sleep_recorder(monkeypatch)
    calls: list[httpx.Request] = []
    transport = make_transport([httpx.ConnectError("boom")], calls)
    async with httpx.AsyncClient(transport=transport) as http_client:
        client = OpenCodeGoClient(base_url=BASE_URL, api_key=API_KEY, http_client=http_client)
        with pytest.raises(LLMProviderError) as exc_info:
            await client.chat([{"role": "user", "content": "привет"}], model="model")

    assert str(exc_info.value) == "LLM-провайдер недоступен, попробуйте позже"
    assert len(calls) == 3
    assert sleeps == [1.0, 3.0]
