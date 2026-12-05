"""Запросы к таблицам Workspace."""

from collections.abc import Sequence
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.users.models import User
from app.modules.workspaces.models import Invite, Membership, Workspace
from app.shared.enums import Role


async def get_by_id(session: AsyncSession, workspace_id: UUID) -> Workspace | None:
    return await session.get(Workspace, workspace_id)


def workspaces_stmt(*, user):
    """Список workspace: super-admin видит все, остальные — по membership."""
    stmt = select(Workspace)
    if not user.is_superadmin:
        stmt = stmt.join(Membership, Membership.workspace_id == Workspace.id).where(
            Membership.user_id == user.id
        )
    return stmt.order_by(Workspace.created_at.asc())


async def create_workspace(
    session: AsyncSession, *, name: str, slug: str, owner_id: UUID
) -> Workspace:
    workspace = Workspace(name=name.strip(), slug=slug, owner_id=owner_id)
    session.add(workspace)
    await session.flush()
    return workspace


async def add_membership(
    session: AsyncSession, *, workspace_id: UUID, user_id: UUID, role: Role
) -> Membership:
    membership = Membership(workspace_id=workspace_id, user_id=user_id, role=role)
    session.add(membership)
    await session.flush()
    return membership


async def get_membership(
    session: AsyncSession, *, workspace_id: UUID, user_id: UUID
) -> Membership | None:
    return await session.scalar(
        select(Membership).where(
            Membership.workspace_id == workspace_id,
            Membership.user_id == user_id,
        )
    )


async def get_roles_for_workspaces(
    session: AsyncSession, *, user_id: UUID, workspace_ids: Sequence[UUID]
) -> dict[UUID, Role]:
    if not workspace_ids:
        return {}
    rows = await session.execute(
        select(Membership.workspace_id, Membership.role).where(
            Membership.user_id == user_id,
            Membership.workspace_id.in_(workspace_ids),
        )
    )
    return {workspace_id: Role(role) for workspace_id, role in rows.all()}


def memberships_stmt(workspace_id: UUID):
    return (
        select(Membership)
        .where(Membership.workspace_id == workspace_id)
        .order_by(Membership.created_at.asc())
    )


async def get_users_by_ids(session: AsyncSession, user_ids: Sequence[UUID]) -> dict[UUID, User]:
    if not user_ids:
        return {}
    rows = await session.scalars(select(User).where(User.id.in_(user_ids)))
    return {user.id: user for user in rows}


def pending_invites_stmt(workspace_id: UUID):
    return (
        select(Invite)
        .where(
            Invite.workspace_id == workspace_id,
            Invite.accepted_at.is_(None),
        )
        .order_by(Invite.created_at.desc())
    )


async def get_invite(
    session: AsyncSession, *, workspace_id: UUID, invite_id: UUID
) -> Invite | None:
    return await session.scalar(
        select(Invite).where(Invite.id == invite_id, Invite.workspace_id == workspace_id)
    )


async def get_invite_by_token_hash(session: AsyncSession, token_hash: str) -> Invite | None:
    return await session.scalar(select(Invite).where(Invite.token_hash == token_hash))


async def get_pending_invite_by_email(
    session: AsyncSession, *, workspace_id: UUID, email: str
) -> Invite | None:
    return await session.scalar(
        select(Invite).where(
            Invite.workspace_id == workspace_id,
            Invite.email == email.strip().lower(),
            Invite.accepted_at.is_(None),
        )
    )


async def create_invite(
    session: AsyncSession,
    *,
    workspace_id: UUID,
    email: str,
    role: Role,
    token_hash: str,
    invited_by_id: UUID,
    expires_at,
) -> Invite:
    invite = Invite(
        workspace_id=workspace_id,
        email=email.strip().lower(),
        role=role,
        token_hash=token_hash,
        invited_by_id=invited_by_id,
        expires_at=expires_at,
    )
    session.add(invite)
    await session.flush()
    return invite


async def delete_invite(session: AsyncSession, invite: Invite) -> None:
    await session.delete(invite)
    await session.flush()


async def delete_workspace(session: AsyncSession, workspace: Workspace) -> None:
    """Удаляет workspace вместе с участниками и приглашениями (без опоры на каскад БД)."""
    await session.execute(delete(Invite).where(Invite.workspace_id == workspace.id))
    await session.execute(delete(Membership).where(Membership.workspace_id == workspace.id))
    await session.delete(workspace)
    await session.flush()
