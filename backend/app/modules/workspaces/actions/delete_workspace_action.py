"""Удаление Workspace: webhook'и, файлы, коллекция Qdrant и записи БД."""

from pathlib import Path

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.crypto import SecretCipher, get_cipher
from app.core.errors import BadRequestError
from app.modules.assistants import repository as assistants_repository
from app.modules.assistants.avatar import delete_avatar_directory
from app.modules.knowledge import repository as documents_repository
from app.modules.knowledge.storage import delete_stored_file
from app.modules.telegram.deps import TelegramClientFactory
from app.modules.telegram.webhook import remove_webhook
from app.modules.workspaces import repository
from app.modules.workspaces.models import Workspace
from app.shared.unit_of_work import UnitOfWork
from app.shared.vector.base import VectorStore


class DeleteWorkspaceAction:
    def __init__(
        self,
        session: AsyncSession,
        *,
        settings: Settings | None = None,
        telegram_factory: TelegramClientFactory | None = None,
        vector_store: VectorStore | None = None,
        cipher: SecretCipher | None = None,
    ) -> None:
        self._session = session
        self._settings = settings or get_settings()
        self._telegram_factory = telegram_factory
        self._vector_store = vector_store
        self._cipher = cipher or get_cipher()

    async def handle(self, *, workspace: Workspace, confirm: bool) -> None:
        if not confirm:
            raise BadRequestError("Для удаления нужен параметр confirm=true")

        assistants = await assistants_repository.list_for_workspace(self._session, workspace.id)
        documents = await documents_repository.list_documents_for_workspace(
            self._session, workspace.id
        )
        if self._telegram_factory is not None:
            for assistant in assistants:
                token = self._cipher.decrypt_or_none(assistant.bot_token_encrypted)
                if token:
                    await remove_webhook(self._telegram_factory(token), assistant)
        if self._vector_store is not None:
            await self._vector_store.delete_collection(workspace.id)

        media_root = Path(self._settings.media_root)
        async with UnitOfWork(self._session):
            for document in documents:
                delete_stored_file(Path(document.storage_path))
            for assistant in assistants:
                delete_avatar_directory(media_root, assistant.id)
            await documents_repository.delete_documents_for_workspace(self._session, workspace.id)
            await assistants_repository.delete_assistants_for_workspace(self._session, workspace.id)
            await repository.delete_workspace(self._session, workspace)
