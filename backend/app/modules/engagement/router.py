"""HTTP-эндпоинты пользователей бота, тегов и рассылок."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status

from app.core.config import get_settings
from app.core.errors import NotFoundError
from app.core.queue import JobQueue, get_job_queue
from app.core.rbac import SessionDep, WorkspaceAdmin
from app.modules.assistants.service import get_assistant_or_404
from app.modules.chat.repository import messages_for_bot_user
from app.modules.chat.schemas import MessageRead, message_read
from app.modules.engagement import repository
from app.modules.engagement.actions.cancel_broadcast_action import (
    CancelBroadcastAction,
)
from app.modules.engagement.actions.create_broadcast_action import (
    CreateBroadcastAction,
)
from app.modules.engagement.actions.update_bot_user_tags_action import (
    UpdateBotUserTagsAction,
)
from app.modules.engagement.models import BotUser, Broadcast
from app.modules.engagement.schemas import (
    BotUserList,
    BotUserRead,
    BotUserTagsUpdate,
    BroadcastCreate,
    BroadcastRead,
    TagCount,
    bot_user_read,
    broadcast_read,
)
from app.shared.pagination import Page, PageParams, page_params, paginate

router = APIRouter(prefix="/api/v1/workspaces", tags=["engagement"])

JobQueueDep = Annotated[JobQueue, Depends(get_job_queue)]
PageDep = Annotated[PageParams, Depends(page_params)]


async def _get_bot_user_or_404(*, assistant_id: UUID, bot_user_id: UUID, session) -> BotUser:
    bot_user = await repository.get_bot_user(
        session, assistant_id=assistant_id, bot_user_id=bot_user_id
    )
    if bot_user is None:
        raise NotFoundError("Пользователь бота не найден")
    return bot_user


@router.get("/{workspace_id}/assistants/{assistant_id}/users", response_model=BotUserList)
async def list_users(
    access: WorkspaceAdmin,
    session: SessionDep,
    assistant_id: UUID,
    params: PageDep,
    tag: Annotated[str | None, Query(max_length=64)] = None,
    search: Annotated[str | None, Query(max_length=128)] = None,
) -> BotUserList:
    await get_assistant_or_404(session, workspace_id=access.workspace.id, assistant_id=assistant_id)
    page = await repository.list_bot_users(session, assistant_id, params, tag=tag, search=search)
    return BotUserList(
        items=[bot_user_read(bot_user) for bot_user in page.items],
        total=page.total,
    )


@router.get(
    "/{workspace_id}/assistants/{assistant_id}/users/tags",
    response_model=list[TagCount],
)
async def list_tags(
    access: WorkspaceAdmin, session: SessionDep, assistant_id: UUID, params: PageDep
) -> list[TagCount]:
    await get_assistant_or_404(session, workspace_id=access.workspace.id, assistant_id=assistant_id)
    tags = await repository.collect_tags(session, assistant_id)
    start = params.offset
    return [TagCount(tag=tag, count=count) for tag, count in tags[start : start + params.page_size]]


@router.get(
    "/{workspace_id}/assistants/{assistant_id}/users/{bot_user_id}",
    response_model=BotUserRead,
)
async def get_user(
    access: WorkspaceAdmin, session: SessionDep, assistant_id: UUID, bot_user_id: UUID
) -> BotUserRead:
    await get_assistant_or_404(session, workspace_id=access.workspace.id, assistant_id=assistant_id)
    bot_user = await _get_bot_user_or_404(
        assistant_id=assistant_id, bot_user_id=bot_user_id, session=session
    )
    return bot_user_read(bot_user)


@router.get(
    "/{workspace_id}/assistants/{assistant_id}/users/{bot_user_id}/messages",
    response_model=list[MessageRead],
)
async def get_user_messages(
    access: WorkspaceAdmin,
    session: SessionDep,
    assistant_id: UUID,
    bot_user_id: UUID,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> list[MessageRead]:
    await get_assistant_or_404(session, workspace_id=access.workspace.id, assistant_id=assistant_id)
    await _get_bot_user_or_404(assistant_id=assistant_id, bot_user_id=bot_user_id, session=session)
    messages = await messages_for_bot_user(session, bot_user_id, limit)
    return [message_read(message) for message in messages]


@router.patch(
    "/{workspace_id}/assistants/{assistant_id}/users/{bot_user_id}",
    response_model=BotUserRead,
)
async def update_user(
    payload: BotUserTagsUpdate,
    access: WorkspaceAdmin,
    session: SessionDep,
    assistant_id: UUID,
    bot_user_id: UUID,
) -> BotUserRead:
    await get_assistant_or_404(session, workspace_id=access.workspace.id, assistant_id=assistant_id)
    bot_user = await _get_bot_user_or_404(
        assistant_id=assistant_id, bot_user_id=bot_user_id, session=session
    )
    bot_user = await UpdateBotUserTagsAction(session).handle(
        bot_user=bot_user, tags_manual=payload.tags_manual
    )
    return bot_user_read(bot_user)


@router.post(
    "/{workspace_id}/assistants/{assistant_id}/broadcasts",
    response_model=BroadcastRead,
    status_code=status.HTTP_201_CREATED,
)
async def create_broadcast(
    payload: BroadcastCreate,
    access: WorkspaceAdmin,
    session: SessionDep,
    queue: JobQueueDep,
    assistant_id: UUID,
) -> BroadcastRead:
    assistant = await get_assistant_or_404(
        session, workspace_id=access.workspace.id, assistant_id=assistant_id
    )
    broadcast = await CreateBroadcastAction(session, settings=get_settings(), queue=queue).handle(
        assistant=assistant,
        tag=payload.tag,
        text=payload.text,
        created_by=access.user,
    )
    return broadcast_read(broadcast)


@router.get(
    "/{workspace_id}/assistants/{assistant_id}/broadcasts",
    response_model=list[BroadcastRead],
)
async def list_broadcasts(
    access: WorkspaceAdmin, session: SessionDep, assistant_id: UUID, params: PageDep
) -> list[BroadcastRead]:
    await get_assistant_or_404(session, workspace_id=access.workspace.id, assistant_id=assistant_id)
    page: Page[Broadcast] = await paginate(
        session, repository.broadcasts_stmt(assistant_id), params
    )
    return [broadcast_read(broadcast) for broadcast in page.items]


@router.get(
    "/{workspace_id}/assistants/{assistant_id}/broadcasts/{broadcast_id}",
    response_model=BroadcastRead,
)
async def get_broadcast(
    access: WorkspaceAdmin,
    session: SessionDep,
    assistant_id: UUID,
    broadcast_id: UUID,
) -> BroadcastRead:
    await get_assistant_or_404(session, workspace_id=access.workspace.id, assistant_id=assistant_id)
    broadcast = await repository.get_broadcast(
        session, assistant_id=assistant_id, broadcast_id=broadcast_id
    )
    if broadcast is None:
        raise NotFoundError("Рассылка не найдена")
    return broadcast_read(broadcast)


@router.post(
    "/{workspace_id}/assistants/{assistant_id}/broadcasts/{broadcast_id}/cancel",
    response_model=BroadcastRead,
)
async def cancel_broadcast(
    access: WorkspaceAdmin,
    session: SessionDep,
    assistant_id: UUID,
    broadcast_id: UUID,
) -> BroadcastRead:
    await get_assistant_or_404(session, workspace_id=access.workspace.id, assistant_id=assistant_id)
    broadcast = await repository.get_broadcast(
        session, assistant_id=assistant_id, broadcast_id=broadcast_id
    )
    if broadcast is None:
        raise NotFoundError("Рассылка не найдена")
    broadcast = await CancelBroadcastAction(session).handle(broadcast=broadcast)
    return broadcast_read(broadcast)
