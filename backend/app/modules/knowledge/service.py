"""Сериализация документа и сервисы чтения базы знаний."""

import logging
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.crypto import SecretCipher, get_cipher
from app.core.errors import NotFoundError, ValidationFailedError
from app.modules.assistants.models import Assistant
from app.modules.knowledge import repository
from app.modules.knowledge.models import Document
from app.modules.knowledge.schemas import (
    DocumentRead,
    ExternalKnowledgeCheckRequest,
    ExternalKnowledgeCheckResult,
    ExternalKnowledgeSettingsRead,
)
from app.shared.rag_search.base import (
    ExternalKnowledgeClient,
    clean_base_url,
)
from app.shared.ssrf import ExternalUrlBlockedError, validate_external_url

logger = logging.getLogger(__name__)

MAX_EXTERNAL_URL_LENGTH = 512
MAX_EXTERNAL_PROJECT_ID_LENGTH = 128
MAX_EXTERNAL_API_KEY_LENGTH = 512

INVALID_URL_MESSAGE = "Некорректный адрес сервиса rag-search"
NOT_CONFIGURED_MESSAGE = "Внешняя база знаний не настроена: заполните адрес, проект и API-ключ"


def document_read(document: Document) -> DocumentRead:
    return DocumentRead(
        id=document.id,
        assistant_id=document.assistant_id,
        workspace_id=document.workspace_id,
        filename=document.filename,
        content_type=document.content_type,
        ext=document.ext,
        size_bytes=document.size_bytes,
        status=document.status,
        error_message=document.error_message,
        chunks_count=document.chunks_count,
        progress=document.progress,
        created_at=document.created_at,
    )


async def get_document_or_404(
    session: AsyncSession,
    *,
    workspace_id: UUID,
    assistant_id: UUID,
    document_id: UUID,
) -> Document:
    document = await repository.get_document(
        session,
        workspace_id=workspace_id,
        assistant_id=assistant_id,
        document_id=document_id,
    )
    if document is None:
        raise NotFoundError("Документ не найден")
    return document


def external_knowledge_settings_read(
    assistant: Assistant, cipher: SecretCipher | None = None
) -> ExternalKnowledgeSettingsRead:
    """Настройки внешней БЗ: ключ расшифровывается только для маски."""
    secret_cipher = cipher or get_cipher()
    return ExternalKnowledgeSettingsRead(
        enabled=bool(assistant.external_kb_enabled),
        url=assistant.external_kb_url,
        project_id=assistant.external_kb_project_id,
        api_key_masked=secret_cipher.masked(assistant.external_kb_api_key_encrypted),
    )


async def normalize_external_url(value: str | None) -> str | None:
    """Адрес внешней БЗ: пустое значение → None, иначе проверенный https-адрес."""
    if value is None:
        return None
    cleaned = value.strip()
    if not cleaned:
        return None
    if len(cleaned) > MAX_EXTERNAL_URL_LENGTH:
        raise ValidationFailedError(
            f"Адрес внешней базы знаний длиннее {MAX_EXTERNAL_URL_LENGTH} символов",
            details={"field": "url"},
        )
    try:
        return await validate_external_url(
            cleaned,
            allowed_hosts=get_settings().external_kb_allowed_hosts,
        )
    except ExternalUrlBlockedError as exc:
        raise ValidationFailedError(exc.message, details={"field": "url"}) from exc


def normalize_external_project_id(value: str | None) -> str | None:
    """Идентификатор проекта rag-search: пустое значение → None."""
    if value is None:
        return None
    cleaned = value.strip()
    if not cleaned:
        return None
    if len(cleaned) > MAX_EXTERNAL_PROJECT_ID_LENGTH:
        raise ValidationFailedError(
            f"Идентификатор проекта длиннее {MAX_EXTERNAL_PROJECT_ID_LENGTH} символов",
            details={"field": "project_id"},
        )
    return cleaned


def normalize_external_api_key(value: str | None) -> str | None:
    """API-ключ rag-search: пустая строка считается отсутствием нового ключа."""
    if value is None:
        return None
    cleaned = value.strip()
    if not cleaned:
        return None
    if len(cleaned) > MAX_EXTERNAL_API_KEY_LENGTH:
        raise ValidationFailedError(
            f"API-ключ длиннее {MAX_EXTERNAL_API_KEY_LENGTH} символов",
            details={"field": "api_key"},
        )
    return cleaned


async def check_external_knowledge(
    assistant: Assistant,
    payload: ExternalKnowledgeCheckRequest | None,
    *,
    client: ExternalKnowledgeClient,
    cipher: SecretCipher | None = None,
) -> ExternalKnowledgeCheckResult:
    """Проверка подключения: переданные значения важнее сохранённых."""
    secret_cipher = cipher or get_cipher()
    request = payload or ExternalKnowledgeCheckRequest()
    url: str | None = (
        request.url.strip()
        if request.url is not None and request.url.strip()
        else (assistant.external_kb_url or "").strip()
    )
    url = url or None
    if url is not None:
        if len(url) > MAX_EXTERNAL_URL_LENGTH:
            return ExternalKnowledgeCheckResult(
                ok=False,
                status="invalid_url",
                message=INVALID_URL_MESSAGE,
            )
        try:
            url = await validate_external_url(
                url,
                allowed_hosts=get_settings().external_kb_allowed_hosts,
            )
        except ExternalUrlBlockedError as exc:
            return ExternalKnowledgeCheckResult(
                ok=False,
                status="invalid_url",
                message=exc.message,
            )
    project_id: str | None = (
        request.project_id.strip()
        if request.project_id is not None and request.project_id.strip()
        else (assistant.external_kb_project_id or "").strip()
    )
    project_id = project_id or None
    api_key = (
        request.api_key.strip() if request.api_key is not None and request.api_key.strip() else None
    )
    if api_key is None:
        api_key = secret_cipher.decrypt_or_none(assistant.external_kb_api_key_encrypted)
    if url is None or project_id is None or not api_key:
        return ExternalKnowledgeCheckResult(
            ok=False,
            status="not_configured",
            message=NOT_CONFIGURED_MESSAGE,
        )
    try:
        result = await client.check_connection(
            base_url=clean_base_url(url) or url,
            api_key=api_key,
            project_id=project_id,
        )
    except Exception as exc:  # проверка не должна ронять HTTP-ответ
        logger.warning(
            "Проверка внешней базы знаний ассистента %s: сбой клиента (%s)",
            assistant.id,
            type(exc).__name__,
        )
        return ExternalKnowledgeCheckResult(
            ok=False,
            status="unavailable",
            message="Не удалось проверить подключение",
        )
    return ExternalKnowledgeCheckResult(
        ok=result.ok,
        status=result.status,
        message=result.message,
    )
