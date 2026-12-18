"""Публичный REST API ассистента: синхронный и асинхронный режимы.

Авторизация — ключ ассистента в заголовке `Authorization: Bearer`. Коды ошибок:
400 (некорректный запрос), 401 (неверный или отозванный ключ), 402 (баланс исчерпан),
403 (ключ выдан другому ассистенту, публичный API ассистента выключен или у ключа нет нужного
права),
404 (задача не найдена или истёк её TTL), 429 (превышен лимит запросов по ключу).
"""

from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, status

from app.core.config import get_settings
from app.core.errors import QueueUnavailableError
from app.core.queue import JobQueue, get_job_queue, safe_enqueue
from app.core.rate_limit import (
    PUBLIC_API_RATE_LIMIT_WINDOW_SECONDS,
    enforce_api_key_rate_limit,
)
from app.core.rbac import SessionDep
from app.modules.orchestrator.dto import AssistantReplyDTO, build_reply_dto
from app.modules.public_api import service
from app.modules.public_api.keys import ApiIdentity, ApiIdentityDep, require_api_scope
from app.modules.public_api.schemas import (
    PublicQueryRequest,
    PublicTaskAccepted,
    PublicTaskStatus,
)
from app.modules.public_api.scopes import SCOPE_QUERY, SCOPE_TASK_STATUS, SCOPE_TASKS
from app.shared.cache import Cache, CacheDep
from app.shared.enums import RequestStatus
from app.shared.llm.deps import ChatClientFactoryDep, EmbedderFactoryDep
from app.shared.rag_search.deps import RagSearchClientDep
from app.shared.responses import ErrorResponse
from app.shared.vector.base import VectorStore
from app.shared.vector.deps import get_vector_store
from app.workers.jobs import JOB_PROCESS_API_REQUEST

router = APIRouter(prefix="/api/v1/public", tags=["assistant-public-api"])

VectorStoreDep = Annotated[VectorStore, Depends(get_vector_store)]
JobQueueDep = Annotated[JobQueue, Depends(get_job_queue)]

# Опрос статуса задачи идёт чаще самого запроса: запас в 10 раз по тому же окну.
TASK_STATUS_LIMIT_FACTOR = 10

ERROR_RESPONSES: dict[int | str, dict[str, Any]] = {
    401: {"model": ErrorResponse, "description": "Неверный или отозванный ключ"},
    402: {"model": ErrorResponse, "description": "Баланс аккаунта исчерпан"},
    403: {
        "model": ErrorResponse,
        "description": (
            "Ключ выдан другому ассистенту, публичный API ассистента выключен "
            "или у ключа нет нужного права"
        ),
    },
    429: {"model": ErrorResponse, "description": "Превышен лимит запросов по ключу"},
}


def rate_limit_per_minute() -> int:
    """Лимит запросов одного ключа публичного API в минуту."""
    return get_settings().public_api_rate_limit_per_minute


async def enforce_rate_limit(
    cache: Cache, identity: ApiIdentity, *, action: str, limit: int
) -> None:
    """Тот же fixed-window, что у auth и workspaces, но ключ — идентификатор ключа API."""
    await enforce_api_key_rate_limit(
        cache,
        api_key_id=identity.api_key.id,
        action=action,
        limit=limit,
        window_seconds=PUBLIC_API_RATE_LIMIT_WINDOW_SECONDS,
    )


@router.post(
    "/assistant/query",
    response_model=AssistantReplyDTO,
    summary="Синхронный запрос к ассистенту",
    responses=ERROR_RESPONSES,
    dependencies=[Depends(require_api_scope(SCOPE_QUERY))],
)
async def query_assistant(
    payload: PublicQueryRequest,
    identity: ApiIdentityDep,
    session: SessionDep,
    cache: CacheDep,
    chat_factory: ChatClientFactoryDep,
    embedder_factory: EmbedderFactoryDep,
    vector_store: VectorStoreDep,
    external_knowledge_client: RagSearchClientDep,
) -> AssistantReplyDTO:
    """Синхронный запрос с assistant_id и вопросом.

    ```bash
    curl -X POST https://panel.example.ru/api/v1/public/assistant/query \\
      -H "Authorization: Bearer ast_…" \\
      -H "Content-Type: application/json" \\
      -d '{"assistant_id": "<uuid>", "message": "Сколько идёт доставка?",
           "external_user_id": "avito-user-42", "channel": "avito"}'
    ```
    """
    await enforce_rate_limit(cache, identity, action="query", limit=rate_limit_per_minute())
    reply = await service.run_query(
        session=session,
        identity=identity,
        payload=payload,
        cache=cache,
        chat_factory=chat_factory,
        embedder_factory=embedder_factory,
        vector_store=vector_store,
        external_knowledge_client=external_knowledge_client,
    )
    await session.commit()
    return build_reply_dto(reply)


@router.post(
    "/assistant/tasks",
    response_model=PublicTaskAccepted,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Асинхронный запрос: создать задачу",
    responses=ERROR_RESPONSES,
    dependencies=[Depends(require_api_scope(SCOPE_TASKS))],
)
async def create_task(
    payload: PublicQueryRequest,
    identity: ApiIdentityDep,
    session: SessionDep,
    cache: CacheDep,
    queue: JobQueueDep,
) -> PublicTaskAccepted:
    """Возвращает 202 и task_id: результат забирается опросом статуса задачи."""
    await enforce_rate_limit(cache, identity, action="tasks", limit=rate_limit_per_minute())
    log = await service.create_task(session=session, identity=identity, payload=payload)
    await session.commit()
    enqueued = await safe_enqueue(queue, JOB_PROCESS_API_REQUEST, str(log.id))
    if not enqueued:
        log.status = RequestStatus.FAILED
        log.error_code = "queue_unavailable"
        log.error_message = "Очередь фоновых задач недоступна"
        await session.commit()
        raise QueueUnavailableError()
    return PublicTaskAccepted(task_id=log.id, status=log.status)


@router.get(
    "/assistant/tasks/{task_id}",
    response_model=PublicTaskStatus,
    summary="Статус и результат задачи",
    dependencies=[Depends(require_api_scope(SCOPE_TASK_STATUS))],
    responses={
        403: ERROR_RESPONSES[403],
        404: {"model": ErrorResponse, "description": "Задача не найдена или истёк её TTL"},
        429: ERROR_RESPONSES[429],
    },
)
async def get_task(
    task_id: UUID,
    identity: ApiIdentityDep,
    session: SessionDep,
    cache: CacheDep,
) -> PublicTaskStatus:
    await enforce_rate_limit(
        cache,
        identity,
        action="task_status",
        limit=rate_limit_per_minute() * TASK_STATUS_LIMIT_FACTOR,
    )
    return await service.task_status(
        session=session,
        identity=identity,
        task_id=task_id,
        settings=get_settings(),
    )
