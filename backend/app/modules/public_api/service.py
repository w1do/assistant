"""Запросы публичного API: выполнение, задачи по task_id и ключи ассистента."""

from datetime import timedelta
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.errors import (
    ConflictError,
    ForbiddenError,
    NotFoundError,
    TaskExpiredError,
    TaskNotFoundError,
)
from app.modules.assistants.models import Assistant
from app.modules.billing import service as billing
from app.modules.chat import repository as chat_repository
from app.modules.chat.models import RequestLog
from app.modules.orchestrator.dto import AssistantReply, AssistantReplyDTO
from app.modules.orchestrator.orchestrator import AssistantOrchestrator, OrchestratorDeps
from app.modules.public_api.keys import ApiIdentity, mask_key, new_api_key
from app.modules.public_api.models import ApiKey
from app.modules.public_api.schemas import (
    ApiKeyCreated,
    ApiKeyRead,
    PublicQueryRequest,
    PublicTaskError,
    PublicTaskStatus,
)
from app.shared.cache import Cache
from app.shared.enums import Channel, RequestStatus
from app.shared.llm.deps import ChatClientFactory, EmbedderFactory
from app.shared.rag_search.base import ExternalKnowledgeClient
from app.shared.time import utcnow
from app.shared.vector.base import VectorStore


async def run_query(
    *,
    session: AsyncSession,
    identity: ApiIdentity,
    payload: PublicQueryRequest,
    cache: Cache,
    chat_factory: ChatClientFactory,
    embedder_factory: EmbedderFactory,
    vector_store: VectorStore,
    external_knowledge_client: ExternalKnowledgeClient | None = None,
    request_log: RequestLog | None = None,
) -> AssistantReply:
    """Синхронный и асинхронный путь: оркестратор сам проверяет баланс и списывает цену."""
    assistant = _check_assistant(identity, payload)
    orchestrator = AssistantOrchestrator(
        OrchestratorDeps(
            session=session,
            assistant=assistant,
            workspace=identity.workspace,
            channel=Channel(payload.channel),
            external_user_id=payload.external_user_id,
            cache=cache,
            chat_factory=chat_factory,
            embedder_factory=embedder_factory,
            vector_store=vector_store,
            settings=get_settings(),
            api_key_id=identity.api_key.id,
            external_knowledge_client=external_knowledge_client,
        )
    )
    return await orchestrator.answer(payload.message, request_log=request_log)


def _check_assistant(identity: ApiIdentity, payload: PublicQueryRequest) -> Assistant:
    """Ключ первичен: чужой assistant_id — 403 без раскрытия данных и без списания."""
    if identity.assistant.id != payload.assistant_id:
        raise ForbiddenError("Ключ выдан другому ассистенту")
    return identity.assistant


async def create_task(
    *,
    session: AsyncSession,
    identity: ApiIdentity,
    payload: PublicQueryRequest,
    settings: Settings | None = None,
) -> RequestLog:
    """Задача для асинхронного режима: баланс проверяется до постановки в очередь."""
    _check_assistant(identity, payload)
    config = settings or get_settings()
    if config.billing_enforced:
        # Цена считается до постановки в очередь: баланса должно хватать именно на неё.
        quote = await billing.price_quote(session, identity.workspace)
        billing.ensure_funds(identity.workspace, quote.price_minor)
    return await chat_repository.create_request_log(
        session,
        workspace_id=identity.workspace.id,
        assistant_id=identity.assistant.id,
        api_key_id=identity.api_key.id,
        channel=Channel(payload.channel),
        external_user_id=payload.external_user_id,
        question=payload.message,
        status=RequestStatus.PENDING,
    )


async def task_status(
    *,
    session: AsyncSession,
    identity: ApiIdentity,
    task_id: UUID,
    settings: Settings | None = None,
) -> PublicTaskStatus:
    """Статус задачи: чужой и неизвестный task_id — 404, истёкший TTL — 404 task_expired.

    Задача должна быть создана ключом API: журнал Telegram-запроса по task_id не отдаём.
    """
    config = settings or get_settings()
    log = await chat_repository.get_request_log(session, task_id)
    if log is None or log.assistant_id != identity.assistant.id or log.api_key_id is None:
        raise TaskNotFoundError()
    if log.created_at < utcnow() - timedelta(minutes=config.api_task_ttl_minutes):
        raise TaskExpiredError()
    if log.status == RequestStatus.FAILED:
        return PublicTaskStatus(
            task_id=log.id,
            status=log.status,
            error=PublicTaskError(
                code=log.error_code or "internal_error",
                message=log.error_message or "Не удалось получить ответ",
            ),
        )
    if log.status == RequestStatus.SUCCEEDED:
        payload = log.response_payload or {"text": log.answer or ""}
        return PublicTaskStatus(
            task_id=log.id,
            status=log.status,
            reply=AssistantReplyDTO.model_validate(payload),
        )
    return PublicTaskStatus(task_id=log.id, status=log.status)


async def list_keys(session: AsyncSession, assistant_id: UUID) -> list[ApiKey]:
    rows = await session.scalars(
        select(ApiKey).where(ApiKey.assistant_id == assistant_id).order_by(ApiKey.created_at.desc())
    )
    return list(rows.all())


async def create_key(
    session: AsyncSession, *, assistant: Assistant, created_by_id: UUID | None
) -> tuple[ApiKey, str]:
    """Второй активный ключ невозможен: гонку отсекает уникальный индекс базы."""
    active = await _active_key(session, assistant.id)
    if active is not None:
        raise _active_key_conflict()
    return await _issue(session, assistant, created_by_id)


async def rotate_key(
    session: AsyncSession, *, assistant: Assistant, created_by_id: UUID | None
) -> tuple[ApiKey, str]:
    """Перевыпуск: все активные ключи отзываются одним UPDATE, новый показывается один раз."""
    await session.execute(
        update(ApiKey)
        .where(ApiKey.assistant_id == assistant.id, ApiKey.is_active.is_(True))
        .values(is_active=False, revoked_at=utcnow())
    )
    return await _issue(session, assistant, created_by_id)


async def revoke_key(session: AsyncSession, *, assistant: Assistant, key_id: UUID) -> ApiKey:
    api_key = await session.scalar(
        select(ApiKey).where(ApiKey.id == key_id, ApiKey.assistant_id == assistant.id)
    )
    if api_key is None:
        raise NotFoundError("Ключ не найден")
    api_key.is_active = False
    api_key.revoked_at = utcnow()
    await session.flush()
    return api_key


async def _issue(
    session: AsyncSession, assistant: Assistant, created_by_id: UUID | None
) -> tuple[ApiKey, str]:
    """Выпуск под savepoint: гонка с параллельным выпуском даёт 409, а не 500."""
    api_key, value = new_api_key(assistant.id, created_by_id=created_by_id)
    try:
        async with session.begin_nested():
            session.add(api_key)
    except IntegrityError:
        raise _active_key_conflict() from None
    await session.flush()
    return api_key, value


async def _active_key(session: AsyncSession, assistant_id: UUID) -> ApiKey | None:
    return await session.scalar(
        select(ApiKey).where(ApiKey.assistant_id == assistant_id, ApiKey.is_active.is_(True))
    )


def _active_key_conflict() -> ConflictError:
    return ConflictError("У ассистента уже есть активный ключ: используйте перевыпуск")


def key_read(api_key: ApiKey, *, value: str | None = None) -> ApiKeyRead:
    masked = mask_key(api_key.prefix, api_key.last4)
    if value is not None:
        return ApiKeyCreated(
            id=api_key.id,
            masked=masked,
            prefix=api_key.prefix,
            last4=api_key.last4,
            is_active=api_key.is_active,
            created_at=api_key.created_at,
            revoked_at=api_key.revoked_at,
            last_used_at=api_key.last_used_at,
            key=value,
        )
    return ApiKeyRead(
        id=api_key.id,
        masked=masked,
        prefix=api_key.prefix,
        last4=api_key.last4,
        is_active=api_key.is_active,
        created_at=api_key.created_at,
        revoked_at=api_key.revoked_at,
        last_used_at=api_key.last_used_at,
    )
