"""Тест-чат в панели и проверка доставки в Telegram."""

import logging
import time
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.crypto import get_cipher
from app.core.errors import (
    AppError,
    BadRequestError,
    LLMNotConfiguredError,
    TelegramError,
)
from app.core.rbac import SessionDep, WorkspaceAdmin, WorkspaceMember
from app.modules.assistants.service import get_assistant_or_404
from app.modules.chat import repository as chat_repository
from app.modules.chat.pipeline import ChatPipeline
from app.modules.chat.prompts import NEUTRAL_ERROR, NEUTRAL_NO_LLM
from app.modules.chat.schemas import (
    ChatSourceRead,
    GuardEventRead,
    RequestLogRead,
    TestChatRequest,
    TestChatResponse,
    TestTelegramFailure,
    TestTelegramResponse,
)
from app.modules.telegram.deps import TelegramClientFactory, get_telegram_client_factory
from app.modules.telegram.webhook import webhook_url
from app.shared.enums import Channel, RequestStatus, WebhookStatus
from app.shared.llm.deps import (
    ChatClientFactory,
    EmbedderFactory,
    get_chat_client_factory,
    get_embedder_factory,
)
from app.shared.pagination import PageParams, page_params, paginate
from app.shared.rag_search.base import ExternalKnowledgeClient
from app.shared.rag_search.deps import RagSearchClientDep
from app.shared.vector.base import VectorStore
from app.shared.vector.deps import get_vector_store

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/workspaces", tags=["chat"])

VectorStoreDep = Annotated[VectorStore, Depends(get_vector_store)]
EmbedderFactoryDep = Annotated[EmbedderFactory, Depends(get_embedder_factory)]
ChatClientFactoryDep = Annotated[ChatClientFactory, Depends(get_chat_client_factory)]
TelegramFactoryDep = Annotated[TelegramClientFactory, Depends(get_telegram_client_factory)]


def build_pipeline(
    *,
    embedder_factory: EmbedderFactory,
    chat_factory: ChatClientFactory,
    vector_store: VectorStore,
    session: AsyncSession | None = None,
    telegram_factory: TelegramClientFactory | None = None,
    deliver_leads: bool = True,
    external_knowledge_client: ExternalKnowledgeClient | None = None,
) -> ChatPipeline:
    return ChatPipeline(
        settings=get_settings(),
        embedder_factory=embedder_factory,
        chat_factory=chat_factory,
        vector_store=vector_store,
        session=session,
        telegram_factory=telegram_factory,
        deliver_leads=deliver_leads,
        external_knowledge_client=external_knowledge_client,
    )


@router.post(
    "/{workspace_id}/assistants/{assistant_id}/test-chat",
    response_model=TestChatResponse,
)
async def test_chat(
    payload: TestChatRequest,
    access: WorkspaceMember,
    session: SessionDep,
    embedder_factory: EmbedderFactoryDep,
    chat_factory: ChatClientFactoryDep,
    telegram_factory: TelegramFactoryDep,
    vector_store: VectorStoreDep,
    external_knowledge_client: RagSearchClientDep,
    assistant_id: UUID,
) -> TestChatResponse:
    assistant = await get_assistant_or_404(
        session, workspace_id=access.workspace.id, assistant_id=assistant_id
    )
    pipeline = build_pipeline(
        embedder_factory=embedder_factory,
        chat_factory=chat_factory,
        vector_store=vector_store,
        session=session,
        telegram_factory=telegram_factory,
        external_knowledge_client=external_knowledge_client,
        # Тест-чат панели не тревожит администраторов: заявка сохраняется для панели.
        deliver_leads=False,
    )
    history = [
        {"role": message.role.value, "content": message.content} for message in payload.history
    ]
    # Тест-чат пишется в журнал запросов: отказ виден в панели, а не только в логе.
    started = time.monotonic()
    log = await chat_repository.create_request_log(
        session,
        workspace_id=access.workspace.id,
        assistant_id=assistant.id,
        channel=Channel.API,
        external_user_id=f"panel:{access.user.id}",
        question=payload.message,
        status=RequestStatus.PENDING,
    )
    try:
        result = await pipeline.answer(
            assistant=assistant,
            workspace=access.workspace,
            question=payload.message,
            history=history,
            external_user_id=f"panel:{access.user.id}",
            channel=Channel.API,
        )
    except LLMNotConfiguredError as exc:
        logger.warning(
            "Тест-чат: LLM не настроен для ассистента %s (%s): %s",
            assistant.id,
            exc.code,
            exc.message,
        )
        await chat_repository.mark_request_failed(
            session, log, error_code=exc.code, error_message=exc.message, started=started
        )
        return TestChatResponse(answer=NEUTRAL_NO_LLM, sources=[], fallback=False, escalated=True)
    except AppError as exc:
        logger.warning(
            "Тест-чат: ошибка пайплайна для ассистента %s (%s): %s",
            assistant.id,
            exc.code,
            exc.message,
            exc_info=True,
        )
        await chat_repository.mark_request_failed(
            session, log, error_code=exc.code, error_message=exc.message, started=started
        )
        return TestChatResponse(answer=NEUTRAL_ERROR, sources=[], fallback=False, escalated=True)
    except Exception as exc:
        # Внешний сбой вне доменных ошибок (например, ответ Qdrant): журнал получает
        # код и текст причины, ответ по-прежнему отдаёт глобальный обработчик.
        logger.exception(
            "Тест-чат: необработанная ошибка для ассистента %s (%s): %s",
            assistant.id,
            type(exc).__name__,
            exc,
        )
        await chat_repository.mark_request_failed(
            session,
            log,
            error_code="internal_error",
            error_message=f"{type(exc).__name__}: {exc}",
            started=started,
        )
        raise
    # Срабатывания страховки, заявка и успешный журнал пишутся в той же сессии.
    await chat_repository.mark_request_succeeded(
        session, log, answer=result.answer, started=started
    )
    return TestChatResponse(
        answer=result.answer,
        sources=[
            ChatSourceRead(
                filename=source.filename,
                page=source.page,
                score=source.score,
                origin=source.origin,
            )
            for source in result.sources
        ],
        fallback=result.fallback,
        escalated=result.escalated,
        lead_id=result.lead_id,
        lead_delivery_status=result.lead_delivery_status,
    )


@router.post(
    "/{workspace_id}/assistants/{assistant_id}/test-telegram",
    response_model=TestTelegramResponse,
)
async def test_telegram(
    access: WorkspaceAdmin,
    session: SessionDep,
    telegram_factory: TelegramFactoryDep,
    assistant_id: UUID,
) -> TestTelegramResponse:
    assistant = await get_assistant_or_404(
        session, workspace_id=access.workspace.id, assistant_id=assistant_id
    )
    token = get_cipher().decrypt_or_none(assistant.bot_token_encrypted)
    if not token:
        raise BadRequestError("Сначала задайте токен бота")
    client = telegram_factory(token)

    # Диагностика регистрации: getWebhookInfo показывает фактический адрес, очередь
    # апдейтов и последнюю ошибку доставки. Прокси может не поддерживать метод —
    # тогда проверка доставки всё равно отвечает успехом.
    expected_url = webhook_url(assistant.id, get_settings())
    webhook_status = assistant.webhook_status
    actual_url: str | None = None
    pending_update_count = 0
    last_error_message: str | None = None
    try:
        info = await client.get_webhook_info()
    except TelegramError:
        logger.warning("Тест Telegram: getWebhookInfo недоступен для ассистента %s", assistant.id)
    else:
        actual_url = info.url
        pending_update_count = info.pending_update_count
        last_error_message = info.last_error_message
        webhook_status = WebhookStatus.OK if info.url == expected_url else WebhookStatus.ERROR

    text = f"Тестовое сообщение от ассистента «{assistant.name}». Связь работает."
    delivered: list[int] = []
    failed: list[TestTelegramFailure] = []
    for admin_id in assistant.admin_ids:
        try:
            await client.send_message(admin_id, text)
        except TelegramError as exc:
            failed.append(TestTelegramFailure(chat_id=admin_id, error=exc.message))
        else:
            delivered.append(admin_id)
    return TestTelegramResponse(
        ok=bool(delivered) and not failed,
        delivered_to=delivered,
        failed=failed,
        webhook_url=actual_url,
        pending_update_count=pending_update_count,
        last_error_message=last_error_message,
        webhook_status=webhook_status,
    )


@router.get(
    "/{workspace_id}/assistants/{assistant_id}/request-logs",
    response_model=list[RequestLogRead],
)
async def get_request_logs(
    access: WorkspaceMember,
    session: SessionDep,
    params: Annotated[PageParams, Depends(page_params)],
    assistant_id: UUID,
    channel: Annotated[Channel | None, Query()] = None,
    status: Annotated[RequestStatus | None, Query()] = None,
) -> list[RequestLogRead]:
    """Логи запросов и ответов ассистента с фильтрами по каналу и статусу."""
    assistant = await get_assistant_or_404(
        session, workspace_id=access.workspace.id, assistant_id=assistant_id
    )
    page = await paginate(
        session,
        chat_repository.request_logs_stmt(assistant.id, channel=channel, status=status),
        params,
    )
    return [RequestLogRead.model_validate(log) for log in page.items]


@router.get(
    "/{workspace_id}/assistants/{assistant_id}/guard-events",
    response_model=list[GuardEventRead],
)
async def get_guard_events(
    access: WorkspaceMember,
    session: SessionDep,
    assistant_id: UUID,
    limit: Annotated[int, Query(ge=1, le=200, description="Сколько событий вернуть")] = 50,
) -> list[GuardEventRead]:
    """Последние срабатывания страховки ассистента: вход и ответ модели."""
    assistant = await get_assistant_or_404(
        session, workspace_id=access.workspace.id, assistant_id=assistant_id
    )
    events = await session.scalars(chat_repository.guard_events_stmt(assistant.id, limit))
    return [GuardEventRead.model_validate(event) for event in events.all()]
