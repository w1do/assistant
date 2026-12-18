"""HTTP-эндпоинты Workspace и приглашений."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response, status

from app.core.config import get_settings
from app.core.crypto import get_cipher
from app.core.queue import JobQueue, get_job_queue
from app.core.rate_limit import rate_limit
from app.core.rbac import (
    CurrentUser,
    SessionDep,
    WorkspaceAdmin,
    WorkspaceMember,
    WorkspaceOwner,
)
from app.modules.audit.service import record_audit
from app.modules.telegram.deps import TelegramClientFactory, get_telegram_client_factory
from app.modules.workspaces.actions.accept_invite_action import AcceptInviteAction
from app.modules.workspaces.actions.create_invite_action import CreateInviteAction
from app.modules.workspaces.actions.create_workspace_action import CreateWorkspaceAction
from app.modules.workspaces.actions.delete_workspace_action import DeleteWorkspaceAction
from app.modules.workspaces.actions.revoke_invite_action import RevokeInviteAction
from app.modules.workspaces.actions.update_workspace_action import UpdateWorkspaceAction
from app.modules.workspaces.schemas import (
    InviteAcceptRead,
    InviteCreate,
    InviteCreated,
    InvitePublic,
    InviteRead,
    MemberItem,
    WorkspaceCreate,
    WorkspaceDetail,
    WorkspaceListItem,
    WorkspaceUpdate,
)
from app.modules.workspaces.service import (
    get_public_invite,
    list_members,
    list_pending_invites,
    list_workspaces,
    workspace_detail,
)
from app.shared.enums import Role
from app.shared.pagination import PageParams, page_params
from app.shared.vector.base import VectorStore
from app.shared.vector.deps import get_vector_store

router = APIRouter(prefix="/api/v1/workspaces", tags=["workspaces"])
invites_router = APIRouter(prefix="/api/v1/invites", tags=["invites"])


@router.get("", response_model=list[WorkspaceListItem])
async def get_workspaces(
    user: CurrentUser,
    session: SessionDep,
    params: Annotated[PageParams, Depends(page_params)],
) -> list[WorkspaceListItem]:
    page = await list_workspaces(session, user, params)
    return page.items


@router.post("", response_model=WorkspaceDetail, status_code=status.HTTP_201_CREATED)
async def create_workspace(
    payload: WorkspaceCreate,
    user: CurrentUser,
    session: SessionDep,
) -> WorkspaceDetail:
    workspace = await CreateWorkspaceAction(session).handle(owner=user, name=payload.name)
    return workspace_detail(workspace, Role.OWNER, get_cipher())


@router.get("/{workspace_id}", response_model=WorkspaceDetail)
async def get_workspace(access: WorkspaceMember) -> WorkspaceDetail:
    return workspace_detail(access.workspace, access.role, get_cipher())


@router.patch("/{workspace_id}", response_model=WorkspaceDetail)
async def update_workspace(
    payload: WorkspaceUpdate,
    access: WorkspaceAdmin,
    session: SessionDep,
) -> WorkspaceDetail:
    workspace = await UpdateWorkspaceAction(session).handle(
        workspace=access.workspace,
        name=payload.name,
        llm_api_key=payload.llm_api_key,
        llm_api_key_provided="llm_api_key" in payload.model_fields_set,
    )
    return workspace_detail(workspace, access.role, get_cipher())


@router.delete("/{workspace_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_workspace(
    access: WorkspaceOwner,
    session: SessionDep,
    telegram_factory: Annotated[TelegramClientFactory, Depends(get_telegram_client_factory)],
    vector_store: Annotated[VectorStore, Depends(get_vector_store)],
    confirm: Annotated[bool, Query(description="Подтверждение удаления")] = False,
) -> Response:
    await DeleteWorkspaceAction(
        session,
        settings=get_settings(),
        telegram_factory=telegram_factory,
        vector_store=vector_store,
    ).handle(workspace=access.workspace, confirm=confirm)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/{workspace_id}/members", response_model=list[MemberItem])
async def get_members(
    access: WorkspaceMember,
    session: SessionDep,
    params: Annotated[PageParams, Depends(page_params)],
) -> list[MemberItem]:
    page = await list_members(session, access.workspace.id, params)
    return page.items


@router.post(
    "/{workspace_id}/invites",
    response_model=InviteCreated,
    status_code=status.HTTP_201_CREATED,
)
async def create_invite(
    payload: InviteCreate,
    access: WorkspaceAdmin,
    session: SessionDep,
    queue: Annotated[JobQueue, Depends(get_job_queue)],
) -> InviteCreated:
    invite, token = await CreateInviteAction(session, settings=get_settings(), queue=queue).handle(
        workspace=access.workspace,
        inviter=access.user,
        email=str(payload.email),
        role=payload.role,
    )
    record_audit(
        session,
        actor=access.user,
        workspace_id=access.workspace.id,
        action="workspace.invite_created",
        target_type="invite",
        target_id=str(invite.id),
        details={"email": invite.email, "role": str(Role(invite.role))},
    )
    await session.commit()
    return InviteCreated(
        id=invite.id,
        email=invite.email,
        role=Role(invite.role),
        expires_at=invite.expires_at,
        token=token,
    )


@router.get("/{workspace_id}/invites", response_model=list[InviteRead])
async def get_invites(
    access: WorkspaceAdmin,
    session: SessionDep,
    params: Annotated[PageParams, Depends(page_params)],
) -> list[InviteRead]:
    page = await list_pending_invites(session, access.workspace.id, params)
    return page.items


@router.delete("/{workspace_id}/invites/{invite_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_invite(
    invite_id: UUID,
    access: WorkspaceAdmin,
    session: SessionDep,
) -> Response:
    await RevokeInviteAction(session).handle(workspace_id=access.workspace.id, invite_id=invite_id)
    record_audit(
        session,
        actor=access.user,
        workspace_id=access.workspace.id,
        action="workspace.invite_revoked",
        target_type="invite",
        target_id=str(invite_id),
    )
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@invites_router.post("/{token}/accept", response_model=InviteAcceptRead)
async def accept_invite(token: str, user: CurrentUser, session: SessionDep) -> InviteAcceptRead:
    invite = await AcceptInviteAction(session).handle(user=user, token=token)
    record_audit(
        session,
        actor=user,
        workspace_id=invite.workspace_id,
        action="workspace.invite_accepted",
        target_type="invite",
        target_id=str(invite.id),
        details={"email": invite.email, "role": str(Role(invite.role))},
    )
    await session.commit()
    return InviteAcceptRead(workspace_id=invite.workspace_id, role=Role(invite.role))


@invites_router.get(
    "/{token}",
    response_model=InvitePublic,
    dependencies=[Depends(rate_limit("invite_view"))],
)
async def get_invite(token: str, session: SessionDep) -> InvitePublic:
    return await get_public_invite(session, token)
