"""Изменение названия и ключа LLM Workspace."""

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.crypto import SecretCipher, get_cipher
from app.modules.workspaces.models import Workspace
from app.shared.unit_of_work import UnitOfWork


class UpdateWorkspaceAction:
    def __init__(self, session: AsyncSession, cipher: SecretCipher | None = None) -> None:
        self._session = session
        self._cipher = cipher or get_cipher()

    async def handle(
        self,
        *,
        workspace: Workspace,
        name: str | None = None,
        llm_api_key: str | None = None,
        llm_api_key_provided: bool = False,
    ) -> Workspace:
        async with UnitOfWork(self._session):
            if name is not None:
                workspace.name = name
            if llm_api_key_provided:
                cleaned = (llm_api_key or "").strip()
                workspace.llm_api_key_encrypted = self._cipher.encrypt(cleaned) if cleaned else None
            await self._session.flush()
        return workspace
