"""Роли и зависимости проверки доступа к Workspace."""

from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from typing import Annotated
from uuid import UUID

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_session
from app.core.errors import (
    EmailNotConfirmedError,
    ForbiddenError,
    NotFoundError,
    UnauthenticatedError,
)
from app.core.security import decode_access_token
from app.modules.users.models import User
from app.modules.workspaces.models import Membership, Workspace
from app.shared.enums import Role

bearer_scheme = HTTPBearer(auto_error=False, description="JWT access-токен")

SessionDep = Annotated[AsyncSession, Depends(get_session)]


async def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
    session: SessionDep,
) -> User:
    """Пользователь из Bearer-токена; без валидного токена — 401."""
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise UnauthenticatedError()
    user_id = decode_access_token(credentials.credentials)
    user = await session.get(User, user_id)
    if user is None or not user.is_active:
        raise UnauthenticatedError()
    if not user.is_email_confirmed:
        raise EmailNotConfirmedError()
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


async def get_current_superadmin(user: CurrentUser) -> User:
    if not user.is_superadmin:
        raise ForbiddenError("Действие доступно только супер-администратору")
    return user


SuperAdmin = Annotated[User, Depends(get_current_superadmin)]


@dataclass(frozen=True)
class WorkspaceAccess:
    """Workspace и эффективная роль пользователя в нём."""

    workspace: Workspace
    role: Role
    user: User


async def resolve_workspace_access(
    session: AsyncSession, user: User, workspace_id: UUID
) -> WorkspaceAccess:
    workspace = await session.get(Workspace, workspace_id)
    if workspace is None:
        raise NotFoundError("Workspace не найден")
    if user.is_superadmin:
        return WorkspaceAccess(workspace=workspace, role=Role.OWNER, user=user)
    membership = await session.scalar(
        select(Membership).where(
            Membership.workspace_id == workspace_id,
            Membership.user_id == user.id,
        )
    )
    if membership is None:
        raise ForbiddenError("Нет доступа к этому Workspace")
    return WorkspaceAccess(workspace=workspace, role=Role(membership.role), user=user)


def get_workspace_or_403(
    required_roles: Sequence[Role] = (),
) -> Callable[..., Awaitable[WorkspaceAccess]]:
    """Фабрика зависимости: 401 без токена, 404 для чужого workspace, 403 без нужной роли.

    Super-admin получает эффективную роль `owner` в любом workspace.
    """

    async def dependency(
        workspace_id: UUID,
        user: CurrentUser,
        session: SessionDep,
    ) -> WorkspaceAccess:
        access = await resolve_workspace_access(session, user, workspace_id)
        if required_roles and access.role not in required_roles:
            raise ForbiddenError("Недостаточно прав для этого действия")
        return access

    return dependency


require_workspace_member = get_workspace_or_403()
require_workspace_admin = get_workspace_or_403([Role.OWNER, Role.ADMIN])
require_workspace_owner = get_workspace_or_403([Role.OWNER])

WorkspaceMember = Annotated[WorkspaceAccess, Depends(require_workspace_member)]
WorkspaceAdmin = Annotated[WorkspaceAccess, Depends(require_workspace_admin)]
WorkspaceOwner = Annotated[WorkspaceAccess, Depends(require_workspace_owner)]
