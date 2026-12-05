"""Ручные теги пользователя бота (LLM-теги не перетираются)."""

from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.engagement.models import BotUser
from app.modules.engagement.schemas import normalize_tags
from app.shared.unit_of_work import UnitOfWork


class UpdateBotUserTagsAction:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def handle(self, *, bot_user: BotUser, tags_manual: list[str]) -> BotUser:
        async with UnitOfWork(self._session):
            bot_user.tags_manual = normalize_tags(tags_manual)
            await self._session.flush()
        return bot_user
