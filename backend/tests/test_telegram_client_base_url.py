"""Базовый URL Telegram Bot API: прокси для РФ и нормализация адреса."""

import httpx

from app.core.config import Settings
from app.modules.telegram.client import TelegramClient

PROXY_BASE_URL = "https://agents-flow-telegram.wotdenike.workers.dev"
TOKEN = "123456:VALID_TEST_TOKEN"


def make_transport(requested: list[httpx.URL]) -> httpx.MockTransport:
    """Мок-транспорт, который запоминает адреса и отвечает успешным getMe."""

    def handler(request: httpx.Request) -> httpx.Response:
        requested.append(request.url)
        return httpx.Response(200, json={"ok": True, "result": {"id": 1, "username": "test_bot"}})

    return httpx.MockTransport(handler)


async def test_client_uses_proxy_base_url() -> None:
    """Клиент ходит в прокси по пути /bot<token>/<method>."""
    requested: list[httpx.URL] = []
    async with httpx.AsyncClient(transport=make_transport(requested)) as http_client:
        client = TelegramClient(TOKEN, base_url=PROXY_BASE_URL, http_client=http_client)
        await client.get_me()

    assert str(requested[0]) == f"{PROXY_BASE_URL}/bot{TOKEN}/getMe"


async def test_trailing_slash_does_not_break_url() -> None:
    """Хвостовой слеш в base_url не даёт двойного слеша перед bot."""
    requested: list[httpx.URL] = []
    async with httpx.AsyncClient(transport=make_transport(requested)) as http_client:
        client = TelegramClient(TOKEN, base_url=f"{PROXY_BASE_URL}/", http_client=http_client)
        await client.get_me()

    url = str(requested[0])
    assert "//bot" not in url
    assert url == f"{PROXY_BASE_URL}/bot{TOKEN}/getMe"


def test_settings_default_base_url_is_proxy(monkeypatch) -> None:
    """Значение по умолчанию в Settings — прокси Bot API для РФ."""
    monkeypatch.delenv("TELEGRAM_API_BASE_URL", raising=False)

    settings = Settings(_env_file=None)

    assert settings.telegram_api_base_url == PROXY_BASE_URL
