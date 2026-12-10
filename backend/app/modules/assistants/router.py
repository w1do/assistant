"""HTTP-эндпоинты ассистентов."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, File, Query, Response, UploadFile, status

from app.core.config import get_settings
from app.core.rate_limit import rate_limit
from app.core.rbac import SessionDep, WorkspaceAdmin, WorkspaceMember
from app.modules.assistants.actions.activate_assistant_action import (
    ActivateAssistantAction,
)
from app.modules.assistants.actions.create_assistant_action import CreateAssistantAction
from app.modules.assistants.actions.deactivate_assistant_action import (
    DeactivateAssistantAction,
)
from app.modules.assistants.actions.delete_assistant_action import DeleteAssistantAction
from app.modules.assistants.actions.duplicate_assistant_action import (
    DuplicateAssistantAction,
)
from app.modules.assistants.actions.update_assistant_action import UpdateAssistantAction
from app.modules.assistants.actions.upload_avatar_action import UploadAvatarAction
from app.modules.assistants.actions.validate_bot_token_action import (
    ValidateBotTokenAction,
)
from app.modules.assistants.actions.validate_new_bot_token_action import (
    ValidateNewBotTokenAction,
)
from app.modules.assistants.avatar import MAX_AVATAR_BYTES
from app.modules.assistants.schemas import (
    AssistantCreate,
    AssistantRead,
    AssistantUpdate,
    ValidateBotTokenRequest,
    ValidateBotTokenResponse,
)
from app.modules.assistants.service import (
    assistant_payload,
    get_assistant_or_404,
    list_assistants,
)
from app.modules.telegram.deps import TelegramClientFactory, get_telegram_client_factory
from app.shared.pagination import PageParams, page_params
from app.shared.vector.base import VectorStore
from app.shared.vector.deps import get_vector_store

router = APIRouter(prefix="/api/v1/workspaces", tags=["assistants"])

TelegramFactoryDep = Annotated[TelegramClientFactory, Depends(get_telegram_client_factory)]
VectorStoreDep = Annotated[VectorStore, Depends(get_vector_store)]


@router.get("/{workspace_id}/assistants", response_model=list[AssistantRead])
async def get_assistants(
    access: WorkspaceMember,
    session: SessionDep,
    params: Annotated[PageParams, Depends(page_params)],
) -> list[AssistantRead]:
    page = await list_assistants(session, access.workspace.id, params)
    return page.items


@router.post(
    "/{workspace_id}/assistants/validate-token",
    response_model=ValidateBotTokenResponse,
    dependencies=[Depends(rate_limit("validate_token"))],
)
async def validate_new_bot_token(
    payload: ValidateBotTokenRequest,
    access: WorkspaceAdmin,
    session: SessionDep,
    telegram_factory: TelegramFactoryDep,
) -> ValidateBotTokenResponse:
    validation = await ValidateNewBotTokenAction(session, telegram_factory=telegram_factory).handle(
        payload.bot_token
    )
    return ValidateBotTokenResponse(
        ok=validation.ok,
        bot_username=validation.bot_username,
        bot_id=validation.bot_id,
        error=validation.error,
    )


@router.post(
    "/{workspace_id}/assistants",
    response_model=AssistantRead,
    status_code=status.HTTP_201_CREATED,
)
async def create_assistant(
    payload: AssistantCreate,
    access: WorkspaceAdmin,
    session: SessionDep,
    telegram_factory: TelegramFactoryDep,
) -> AssistantRead:
    assistant = await CreateAssistantAction(
        session,
        settings=get_settings(),
        telegram_factory=telegram_factory,
    ).handle(
        workspace=access.workspace,
        name=payload.name,
        system_prompt=payload.system_prompt,
        tone=payload.tone,
        language=payload.language,
        admin_ids=payload.admin_ids,
        bot_token=payload.bot_token,
        reactivation_enabled=payload.reactivation_enabled,
        reactivation_days=payload.reactivation_days,
        reactivation_text=payload.reactivation_text,
        strict_mode=payload.strict_mode,
        topic_scope=payload.topic_scope,
        blocked_topics=payload.blocked_topics,
    )
    return await assistant_payload(session, assistant)


@router.get("/{workspace_id}/assistants/{assistant_id}", response_model=AssistantRead)
async def get_assistant(
    access: WorkspaceMember, session: SessionDep, assistant_id: UUID
) -> AssistantRead:
    assistant = await get_assistant_or_404(
        session, workspace_id=access.workspace.id, assistant_id=assistant_id
    )
    return await assistant_payload(session, assistant)


@router.patch("/{workspace_id}/assistants/{assistant_id}", response_model=AssistantRead)
async def update_assistant(
    payload: AssistantUpdate,
    access: WorkspaceAdmin,
    session: SessionDep,
    telegram_factory: TelegramFactoryDep,
    assistant_id: UUID,
) -> AssistantRead:
    assistant = await get_assistant_or_404(
        session, workspace_id=access.workspace.id, assistant_id=assistant_id
    )
    changes = payload.model_dump(exclude_unset=True)
    assistant = await UpdateAssistantAction(
        session,
        settings=get_settings(),
        telegram_factory=telegram_factory,
    ).handle(assistant=assistant, changes=changes)
    return await assistant_payload(session, assistant)


@router.delete("/{workspace_id}/assistants/{assistant_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_assistant(
    access: WorkspaceAdmin,
    session: SessionDep,
    telegram_factory: TelegramFactoryDep,
    vector_store: VectorStoreDep,
    assistant_id: UUID,
    confirm: Annotated[bool, Query(description="Подтверждение удаления")] = False,
) -> Response:
    assistant = await get_assistant_or_404(
        session, workspace_id=access.workspace.id, assistant_id=assistant_id
    )
    await DeleteAssistantAction(
        session,
        settings=get_settings(),
        telegram_factory=telegram_factory,
        vector_store=vector_store,
    ).handle(assistant=assistant, confirm=confirm)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/{workspace_id}/assistants/{assistant_id}/duplicate",
    response_model=AssistantRead,
    status_code=status.HTTP_201_CREATED,
)
async def duplicate_assistant(
    access: WorkspaceAdmin, session: SessionDep, assistant_id: UUID
) -> AssistantRead:
    assistant = await get_assistant_or_404(
        session, workspace_id=access.workspace.id, assistant_id=assistant_id
    )
    clone = await DuplicateAssistantAction(session).handle(assistant=assistant)
    return await assistant_payload(session, clone)


@router.post("/{workspace_id}/assistants/{assistant_id}/activate", response_model=AssistantRead)
async def activate_assistant(
    access: WorkspaceAdmin,
    session: SessionDep,
    telegram_factory: TelegramFactoryDep,
    assistant_id: UUID,
) -> AssistantRead:
    assistant = await get_assistant_or_404(
        session, workspace_id=access.workspace.id, assistant_id=assistant_id
    )
    assistant = await ActivateAssistantAction(
        session, settings=get_settings(), telegram_factory=telegram_factory
    ).handle(assistant=assistant)
    return await assistant_payload(session, assistant)


@router.post("/{workspace_id}/assistants/{assistant_id}/deactivate", response_model=AssistantRead)
async def deactivate_assistant(
    access: WorkspaceAdmin,
    session: SessionDep,
    telegram_factory: TelegramFactoryDep,
    assistant_id: UUID,
) -> AssistantRead:
    assistant = await get_assistant_or_404(
        session, workspace_id=access.workspace.id, assistant_id=assistant_id
    )
    assistant = await DeactivateAssistantAction(
        session, settings=get_settings(), telegram_factory=telegram_factory
    ).handle(assistant=assistant)
    return await assistant_payload(session, assistant)


@router.post(
    "/{workspace_id}/assistants/{assistant_id}/validate-token",
    response_model=ValidateBotTokenResponse,
)
async def validate_bot_token(
    payload: ValidateBotTokenRequest,
    access: WorkspaceAdmin,
    telegram_factory: TelegramFactoryDep,
) -> ValidateBotTokenResponse:
    validation = await ValidateBotTokenAction(telegram_factory=telegram_factory).handle(
        payload.bot_token
    )
    return ValidateBotTokenResponse(
        ok=validation.ok,
        bot_username=validation.bot_username,
        bot_id=validation.bot_id,
        error=validation.error,
    )


@router.post("/{workspace_id}/assistants/{assistant_id}/avatar", response_model=AssistantRead)
async def upload_avatar(
    access: WorkspaceAdmin,
    session: SessionDep,
    assistant_id: UUID,
    file: Annotated[UploadFile, File(description="PNG, JPEG или WebP до 2 МБ")],
) -> AssistantRead:
    assistant = await get_assistant_or_404(
        session, workspace_id=access.workspace.id, assistant_id=assistant_id
    )
    data = await file.read(MAX_AVATAR_BYTES + 1)
    assistant = await UploadAvatarAction(session, settings=get_settings()).handle(
        assistant=assistant, data=data
    )
    return await assistant_payload(session, assistant)
