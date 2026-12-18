"""Чтение Workspace, участников и приглашений."""

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.crypto import SecretCipher
from app.core.errors import NotFoundError
from app.core.security import hash_token
from app.modules.users.models import User
from app.modules.workspaces import repository
from app.modules.workspaces.models import Membership, Workspace
from app.modules.workspaces.schemas import (
    InvitePublic,
    InviteRead,
    MemberItem,
    WorkspaceDetail,
    WorkspaceListItem,
)
from app.shared.enums import Role
from app.shared.pagination import Page, PageParams, paginate
from app.shared.time import ensure_utc, utcnow


async def list_workspaces(
    session: AsyncSession, user: User, params: PageParams
) -> Page[WorkspaceListItem]:
    page: Page[Workspace] = await paginate(session, repository.workspaces_stmt(user=user), params)
    roles = (
        {workspace.id: Role.OWNER for workspace in page.items}
        if user.is_superadmin
        else await repository.get_roles_for_workspaces(
            session,
            user_id=user.id,
            workspace_ids=[workspace.id for workspace in page.items],
        )
    )
    return Page(
        items=[
            WorkspaceListItem(
                id=workspace.id,
                name=workspace.name,
                slug=workspace.slug,
                role=roles.get(workspace.id, Role.EDITOR),
                created_at=workspace.created_at,
            )
            for workspace in page.items
        ],
        total=page.total,
        page=page.page,
        page_size=page.page_size,
    )


def workspace_detail(workspace: Workspace, role: Role, cipher: SecretCipher) -> WorkspaceDetail:
    return WorkspaceDetail(
        id=workspace.id,
        name=workspace.name,
        slug=workspace.slug,
        role=role,
        llm_api_key_masked=cipher.masked(workspace.llm_api_key_encrypted),
        created_at=workspace.created_at,
        updated_at=workspace.updated_at,
    )


async def list_members(
    session: AsyncSession, workspace_id: UUID, params: PageParams
) -> Page[MemberItem]:
    page: Page[Membership] = await paginate(
        session, repository.memberships_stmt(workspace_id), params
    )
    users = await repository.get_users_by_ids(
        session, [membership.user_id for membership in page.items]
    )
    items = [
        MemberItem(
            user_id=membership.user_id,
            email=users[membership.user_id].email,
            full_name=users[membership.user_id].full_name,
            role=Role(membership.role),
            created_at=membership.created_at,
        )
        for membership in page.items
        if membership.user_id in users
    ]
    return Page(items=items, total=page.total, page=page.page, page_size=page.page_size)


async def list_pending_invites(
    session: AsyncSession, workspace_id: UUID, params: PageParams
) -> Page[InviteRead]:
    return await paginate(
        session,
        repository.pending_invites_stmt(workspace_id),
        params,
        converter=InviteRead,
    )


async def get_public_invite(session: AsyncSession, token: str) -> InvitePublic:
    """Публичная информация о приглашении по токену (экран принятия)."""
    invite = await repository.get_invite_by_token_hash(session, hash_token(token))
    if invite is None:
        raise NotFoundError("Приглашение не найдено")
    workspace = await session.get(Workspace, invite.workspace_id)
    if workspace is None:
        raise NotFoundError("Workspace не найден")
    if invite.accepted_at is not None:
        status = "accepted"
    elif ensure_utc(invite.expires_at) <= utcnow():
        status = "expired"
    else:
        status = "pending"
    return InvitePublic(
        workspace_name=workspace.name,
        email=invite.email,
        role=Role(invite.role),
        expires_at=invite.expires_at,
        status=status,
    )
