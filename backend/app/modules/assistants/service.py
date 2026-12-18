"""Чтение ассистентов и сериализация карточки с маской токена."""

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.crypto import SecretCipher, get_cipher
from app.core.errors import NotFoundError
from app.modules.assistants import repository
from app.modules.assistants.models import Assistant
from app.modules.assistants.schemas import AssistantRead
from app.modules.knowledge import repository as documents_repository
from app.shared.pagination import Page, PageParams, paginate


def assistant_read(
    assistant: Assistant,
    cipher: SecretCipher | None = None,
    *,
    documents_count: int = 0,
) -> AssistantRead:
    secret_cipher = cipher or get_cipher()
    return AssistantRead(
        id=assistant.id,
        workspace_id=assistant.workspace_id,
        name=assistant.name,
        avatar_url=assistant.avatar_url,
        bot_username=assistant.bot_username,
        telegram_bot_id=assistant.telegram_bot_id,
        bot_token_masked=secret_cipher.masked(assistant.bot_token_encrypted),
        admin_ids=list(assistant.admin_ids or []),
        system_prompt=assistant.system_prompt,
        tone=assistant.tone,
        language=assistant.language,
        is_active=assistant.is_active,
        api_enabled=assistant.api_enabled,
        webhook_status=assistant.webhook_status,
        webhook_error=assistant.webhook_error,
        reactivation_enabled=assistant.reactivation_enabled,
        reactivation_days=assistant.reactivation_days,
        reactivation_text=assistant.reactivation_text,
        strict_mode=assistant.strict_mode,
        topic_scope=assistant.topic_scope,
        blocked_topics=list(assistant.blocked_topics or []),
        documents_count=documents_count,
        created_at=assistant.created_at,
        updated_at=assistant.updated_at,
    )


async def assistant_payload(session: AsyncSession, assistant: Assistant) -> AssistantRead:
    """Карточка с числом документов (для одиночных ответов)."""
    counts = await documents_repository.counts_for_assistants(session, [assistant.id])
    return assistant_read(assistant, get_cipher(), documents_count=counts.get(assistant.id, 0))


async def list_assistants(
    session: AsyncSession, workspace_id: UUID, params: PageParams
) -> Page[AssistantRead]:
    page: Page[Assistant] = await paginate(
        session, repository.assistants_stmt(workspace_id), params
    )
    counts = await documents_repository.counts_for_assistants(
        session, [assistant.id for assistant in page.items]
    )
    cipher = get_cipher()
    return Page(
        items=[
            assistant_read(assistant, cipher, documents_count=counts.get(assistant.id, 0))
            for assistant in page.items
        ],
        total=page.total,
        page=page.page,
        page_size=page.page_size,
    )


async def get_assistant_or_404(
    session: AsyncSession, *, workspace_id: UUID, assistant_id: UUID
) -> Assistant:
    assistant = await repository.get_assistant(
        session, workspace_id=workspace_id, assistant_id=assistant_id
    )
    if assistant is None:
        raise NotFoundError("Ассистент не найден")
    return assistant
