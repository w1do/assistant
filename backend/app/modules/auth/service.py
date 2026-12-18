"""Сессии и профиль текущего пользователя."""

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.security import (
    create_access_token,
    generate_refresh_token,
    hash_token,
    refresh_token_ttl,
)
from app.modules.auth import repository
from app.modules.auth.schemas import MembershipInfo
from app.modules.users.models import User
from app.modules.workspaces.models import Membership, Workspace
from app.shared.enums import Role
from app.shared.time import utcnow


@dataclass(frozen=True)
class IssuedSession:
    user: User
    access_token: str
    expires_in: int
    refresh_token: str
    refresh_expires_at: datetime
    refresh_max_age: int


async def issue_session(
    session: AsyncSession,
    *,
    user: User,
    remember: bool,
    user_agent: str | None = None,
    ip: str | None = None,
    settings: Settings | None = None,
) -> IssuedSession:
    """Выпускает access-токен и новую refresh-сессию (без commit: это делает action)."""
    config = settings or get_settings()
    access_token, expires_in = create_access_token(user.id, config)
    refresh_token = generate_refresh_token()
    ttl = refresh_token_ttl(remember, config)
    record = await repository.create_refresh_token(
        session,
        user_id=user.id,
        token_hash=hash_token(refresh_token),
        remember=remember,
        expires_at=utcnow() + ttl,
        user_agent=user_agent,
        ip=ip,
    )
    return IssuedSession(
        user=user,
        access_token=access_token,
        expires_in=expires_in,
        refresh_token=refresh_token,
        refresh_expires_at=record.expires_at,
        refresh_max_age=int(ttl.total_seconds()),
    )


async def get_memberships(session: AsyncSession, user: User) -> list[MembershipInfo]:
    """Super-admin видит все Workspace с ролью owner, остальные — только свои."""
    if user.is_superadmin:
        owned_rows = await session.execute(
            select(Workspace.id, Workspace.name).order_by(Workspace.created_at.asc())
        )
        return [
            MembershipInfo(workspace_id=workspace_id, workspace_name=name, role=Role.OWNER)
            for workspace_id, name in owned_rows.all()
        ]
    member_rows = await session.execute(
        select(Workspace.id, Workspace.name, Membership.role)
        .join(Membership, Membership.workspace_id == Workspace.id)
        .where(Membership.user_id == user.id)
        .order_by(Workspace.created_at.asc())
    )
    return [
        MembershipInfo(workspace_id=workspace_id, workspace_name=name, role=Role(role))
        for workspace_id, name, role in member_rows.all()
    ]
