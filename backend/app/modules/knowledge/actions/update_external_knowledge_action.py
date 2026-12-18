"""Обновление настроек внешней базы знаний ассистента."""

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.crypto import SecretCipher, get_cipher
from app.core.errors import ValidationFailedError
from app.modules.assistants.models import Assistant
from app.modules.knowledge.schemas import ExternalKnowledgeSettingsUpdate
from app.modules.knowledge.service import (
    normalize_external_api_key,
    normalize_external_project_id,
    normalize_external_url,
)
from app.shared.unit_of_work import UnitOfWork


class UpdateExternalKnowledgeAction:
    """Записывает настройки на ассистента; сервис rag-search не вызывается."""

    def __init__(
        self,
        session: AsyncSession,
        *,
        cipher: SecretCipher | None = None,
    ) -> None:
        self._session = session
        self._cipher = cipher or get_cipher()

    async def handle(
        self,
        *,
        assistant: Assistant,
        payload: ExternalKnowledgeSettingsUpdate,
    ) -> Assistant:
        url = await normalize_external_url(payload.url)
        project_id = normalize_external_project_id(payload.project_id)
        new_api_key = normalize_external_api_key(payload.api_key)
        if payload.clear_api_key and new_api_key:
            raise ValidationFailedError(
                "Нельзя одновременно передать новый API-ключ и очистить прежний",
                details={"field": "clear_api_key"},
            )

        encrypted_key = assistant.external_kb_api_key_encrypted
        if new_api_key:
            encrypted_key = self._cipher.encrypt(new_api_key)
        elif payload.clear_api_key:
            encrypted_key = None

        if payload.enabled:
            missing: list[str] = []
            if url is None:
                missing.append("url")
            if project_id is None:
                missing.append("project_id")
            if encrypted_key is None:
                missing.append("api_key")
            if missing:
                raise ValidationFailedError(
                    "Для включения внешней базы знаний заполните адрес, проект и API-ключ",
                    details={"fields": missing},
                )

        async with UnitOfWork(self._session):
            assistant.external_kb_enabled = payload.enabled
            assistant.external_kb_url = url
            assistant.external_kb_project_id = project_id
            assistant.external_kb_api_key_encrypted = encrypted_key
            await self._session.flush()
        return assistant
