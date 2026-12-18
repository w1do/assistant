"""Принятие приглашения: создаёт membership"""

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import (
    BadRequestError,
    ConflictError,
    EmailNotConfirmedError,
    ForbiddenError,
    NotFoundError,
)
from app.core.security import hash_token
from app.modules.users.models import User
from app.modules.workspaces import repository
from app.modules.workspaces.models import Invite
from app.shared.enums import Role
from app.shared.time import ensure_utc, utcnow
from app.shared.unit_of_work import UnitOfWork


class AcceptInviteAction:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def handle(self, *, user: User, token: str) -> Invite:
        invite = await repository.get_invite_by_token_hash(self._session, hash_token(token))
        if invite is None:
            raise NotFoundError("Приглашение не найдено")
        if invite.accepted_at is not None:
            raise ConflictError("Приглашение уже принято")
        if ensure_utc(invite.expires_at) <= utcnow():
            raise BadRequestError("Срок действия приглашения истёк")
        if invite.email != user.email.strip().lower():
            raise ForbiddenError("Приглашение выдано на другой email")
        if not user.is_email_confirmed:
            raise EmailNotConfirmedError()
        existing = await repository.get_membership(
            self._session, workspace_id=invite.workspace_id, user_id=user.id
        )
        if existing is not None:
            raise ConflictError("Вы уже участвуете в этом Workspace")

        async with UnitOfWork(self._session):
            await repository.add_membership(
                self._session,
                workspace_id=invite.workspace_id,
                user_id=user.id,
                role=Role(invite.role),
            )
            invite.accepted_at = utcnow()
            await self._session.flush()
        return invite
