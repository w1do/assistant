"""Удаление ассистента: webhook, вектора, документы и аватар."""

from pathlib import Path

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.crypto import SecretCipher, get_cipher
from app.core.errors import BadRequestError
from app.modules.assistants import repository
from app.modules.assistants.avatar import delete_avatar
from app.modules.assistants.models import Assistant
from app.modules.knowledge import repository as documents_repository
from app.modules.knowledge.storage import delete_stored_file
from app.modules.telegram.deps import TelegramClientFactory
from app.modules.telegram.webhook import remove_webhook
from app.shared.unit_of_work import UnitOfWork
from app.shared.vector.base import VectorStore


class DeleteAssistantAction:
    def __init__(
        self,
        session: AsyncSession,
        *,
        settings: Settings | None = None,
        telegram_factory: TelegramClientFactory,
        vector_store: VectorStore,
        cipher: SecretCipher | None = None,
    ) -> None:
        self._session = session
        self._settings = settings or get_settings()
        self._telegram_factory = telegram_factory
        self._vector_store = vector_store
        self._cipher = cipher or get_cipher()

    async def handle(self, *, assistant: Assistant, confirm: bool) -> None:
        if not confirm:
            raise BadRequestError("Для удаления нужен параметр confirm=true")
        workspace_id = assistant.workspace_id
        token = self._cipher.decrypt_or_none(assistant.bot_token_encrypted)
        if token:
            await remove_webhook(self._telegram_factory(token), assistant)

        documents = await documents_repository.list_documents_for_assistant(
            self._session, assistant.id
        )
        await self._vector_store.delete_assistant(workspace_id, assistant.id)
        async with UnitOfWork(self._session):
            for document in documents:
                delete_stored_file(Path(document.storage_path))
            await documents_repository.delete_documents_for_assistant(self._session, assistant.id)
            delete_avatar(Path(self._settings.media_root), assistant.avatar_url)
            await repository.delete_assistant(self._session, assistant)
