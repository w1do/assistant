"""Проверка токена бота через getMe для wizard."""

from dataclasses import dataclass

from app.core.errors import AppError
from app.modules.telegram.deps import TelegramClientFactory


@dataclass(frozen=True)
class BotTokenValidation:
    ok: bool
    bot_username: str | None = None
    bot_id: int | None = None
    error: str | None = None


class ValidateBotTokenAction:
    def __init__(self, *, telegram_factory: TelegramClientFactory) -> None:
        self._telegram_factory = telegram_factory

    async def handle(self, bot_token: str) -> BotTokenValidation:
        try:
            bot_info = await self._telegram_factory(bot_token.strip()).get_me()
        except AppError as exc:
            return BotTokenValidation(ok=False, error=exc.message)
        return BotTokenValidation(ok=True, bot_username=bot_info.username, bot_id=bot_info.bot_id)
