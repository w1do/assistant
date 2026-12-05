"""Загрузка аватара ассистента (PNG/JPEG/WebP до 2 МБ)."""

from pathlib import Path

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.errors import FileCorruptedError, FileTooLargeError
from app.modules.assistants.avatar import MAX_AVATAR_BYTES, delete_avatar, save_avatar
from app.modules.assistants.models import Assistant
from app.shared.unit_of_work import UnitOfWork


class UploadAvatarAction:
    def __init__(self, session: AsyncSession, *, settings: Settings | None = None) -> None:
        self._session = session
        self._settings = settings or get_settings()

    async def handle(self, *, assistant: Assistant, data: bytes) -> Assistant:
        if len(data) > MAX_AVATAR_BYTES:
            raise FileTooLargeError("Аватар больше 2 МБ")
        if not data:
            raise FileCorruptedError("Файл аватара пустой")
        media_root = Path(self._settings.media_root)
        async with UnitOfWork(self._session):
            previous_url = assistant.avatar_url
            assistant.avatar_url = save_avatar(media_root, assistant.id, data)
            await self._session.flush()
        delete_avatar(media_root, previous_url)
        return assistant
