"""Проверка токена нового бота до создания ассистента (мастер)."""

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.modules.assistants import repository
from app.modules.assistants.actions.validate_bot_token_action import (
    BotTokenValidation,
)
from app.modules.telegram.deps import TelegramClientFactory


class ValidateNewBotTokenAction:
    """Проверяет getMe и что бот ещё не привязан к другому ассистенту."""

    def __init__(self, session: AsyncSession, *, telegram_factory: TelegramClientFactory) -> None:
        self._session = session
        self._telegram_factory = telegram_factory

    async def handle(self, bot_token: str) -> BotTokenValidation:
        token = bot_token.strip()
        try:
            bot_info = await self._telegram_factory(token).get_me()
        except AppError as exc:
            return BotTokenValidation(ok=False, error=exc.message)

        existing = await repository.get_by_telegram_bot_id(self._session, bot_info.bot_id)
        if existing is not None:
            return BotTokenValidation(
                ok=False,
                bot_username=bot_info.username,
                bot_id=bot_info.bot_id,
                error=f"Бот уже привязан к ассистенту «{existing.name}»",
            )
        return BotTokenValidation(ok=True, bot_username=bot_info.username, bot_id=bot_info.bot_id)
