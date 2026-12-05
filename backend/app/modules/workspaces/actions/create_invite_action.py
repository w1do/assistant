"""Приглашение участника в Workspace."""

from datetime import timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.errors import ConflictError
from app.core.queue import JobQueue, safe_enqueue
from app.core.security import generate_refresh_token, hash_token
from app.modules.users import repository as users_repository
from app.modules.users.models import User
from app.modules.workspaces import repository
from app.modules.workspaces.models import Invite, Workspace
from app.shared.enums import Role
from app.shared.time import utcnow
from app.shared.unit_of_work import UnitOfWork
from app.workers.jobs import JOB_SEND_INVITE_EMAIL


class CreateInviteAction:
    def __init__(
        self,
        session: AsyncSession,
        settings: Settings | None = None,
        queue: JobQueue | None = None,
    ) -> None:
        self._session = session
        self._settings = settings or get_settings()
        self._queue = queue

    async def handle(
        self, *, workspace: Workspace, inviter: User, email: str, role: Role
    ) -> tuple[Invite, str]:
        """Возвращает приглашение и его сырой токен (в БД хранится только хеш)."""
        normalized_email = email.strip().lower()
        user = await users_repository.get_by_email(self._session, normalized_email)
        if user is not None and await repository.get_membership(
            self._session, workspace_id=workspace.id, user_id=user.id
        ):
            raise ConflictError("Пользователь уже участвует в этом Workspace")
        if await repository.get_pending_invite_by_email(
            self._session, workspace_id=workspace.id, email=normalized_email
        ):
            raise ConflictError("Приглашение на этот email уже отправлено")

        token = generate_refresh_token()
        expires_at = utcnow() + timedelta(days=self._settings.invite_ttl_days)
        async with UnitOfWork(self._session):
            invite = await repository.create_invite(
                self._session,
                workspace_id=workspace.id,
                email=normalized_email,
                role=role,
                token_hash=hash_token(token),
                invited_by_id=inviter.id,
                expires_at=expires_at,
            )
        await safe_enqueue(
            self._queue,
            JOB_SEND_INVITE_EMAIL,
            to=invite.email,
            workspace_name=workspace.name,
            role=str(Role(invite.role)),
            token=token,
        )
        return invite, token
