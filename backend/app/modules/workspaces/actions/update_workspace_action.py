"""Изменение настроек Workspace: название, ключи LLM, эндпоинты чата и эмбеддингов.

Семантика полей: непереданное не меняется; пустая строка или null сбрасывает
значение к умолчанию (None). URL проходят проверку на приватные адреса (SSRF).
"""

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.crypto import SecretCipher, get_cipher
from app.modules.workspaces.models import Workspace
from app.modules.workspaces.schemas import WorkspaceUpdate
from app.shared.llm.url_guard import validate_llm_url
from app.shared.unit_of_work import UnitOfWork

# Поле схемы → колонка Workspace: ключи хранятся зашифрованными.
_KEY_FIELDS = {
    "llm_api_key": "llm_api_key_encrypted",
    "llm_chat_api_key": "llm_chat_api_key_encrypted",
    "llm_embedding_api_key": "llm_embedding_api_key_encrypted",
}
_URL_FIELDS = ("llm_chat_base_url", "llm_embedding_base_url")
_PLAIN_FIELDS = ("llm_chat_model", "llm_embedding_provider", "llm_embedding_model")


class UpdateWorkspaceAction:
    def __init__(self, session: AsyncSession, cipher: SecretCipher | None = None) -> None:
        self._session = session
        self._cipher = cipher or get_cipher()

    async def handle(
        self,
        *,
        workspace: Workspace,
        payload: WorkspaceUpdate,
        settings: Settings | None = None,
    ) -> Workspace:
        config = settings or get_settings()
        provided = payload.model_fields_set
        async with UnitOfWork(self._session):
            if payload.name is not None:
                workspace.name = payload.name
            for field in _URL_FIELDS:
                if field in provided:
                    raw = (getattr(payload, field) or "").strip()
                    validated = (
                        validate_llm_url(raw, allow_private=config.llm_allow_private_llm_urls)
                        if raw
                        else None
                    )
                    setattr(workspace, field, validated)
            for field in _PLAIN_FIELDS:
                if field in provided:
                    raw = (getattr(payload, field) or "").strip()
                    setattr(workspace, field, raw or None)
            for field, column in _KEY_FIELDS.items():
                if field in provided:
                    cleaned = (getattr(payload, field) or "").strip()
                    setattr(workspace, column, self._cipher.encrypt(cleaned) if cleaned else None)
            await self._session.flush()
        return workspace
