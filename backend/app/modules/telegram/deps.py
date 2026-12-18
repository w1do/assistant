"""Фабрика Telegram-клиентов как FastAPI-зависимость (в тестах подменяется)."""

from collections.abc import Callable

import httpx

from app.core.config import Settings, get_settings
from app.modules.telegram.client import TelegramClient, TelegramClientProtocol

TelegramClientFactory = Callable[[str], TelegramClientProtocol]


class BotClientFactory:
    def __init__(
        self,
        settings: Settings | None = None,
        *,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self._settings = settings or get_settings()
        self._http_client = http_client

    def __call__(self, token: str) -> TelegramClientProtocol:
        return TelegramClient(
            token,
            base_url=self._settings.telegram_api_base_url,
            http_client=self._http_client,
        )


def get_telegram_client_factory() -> TelegramClientFactory:
    return BotClientFactory(get_settings())
