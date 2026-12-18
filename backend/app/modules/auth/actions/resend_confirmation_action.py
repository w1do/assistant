"""Повторная отправка письма подтверждения email."""

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.queue import JobQueue
from app.modules.auth import repository
from app.modules.auth.confirmations import (
    create_confirmation_token,
    enqueue_confirmation_email,
)
from app.modules.users import repository as users_repository
from app.shared.time import utcnow
from app.shared.unit_of_work import UnitOfWork


class ResendConfirmationAction:
    def __init__(
        self,
        session: AsyncSession,
        *,
        settings: Settings | None = None,
        queue: JobQueue | None = None,
    ) -> None:
        self._session = session
        self._settings = settings or get_settings()
        self._queue = queue

    async def handle(self, *, email: str) -> None:
        user = await users_repository.get_by_email(self._session, email)
        if user is None or user.is_email_confirmed:
            return
        async with UnitOfWork(self._session):
            await repository.invalidate_confirmation_tokens(
                self._session, user.id, used_at=utcnow()
            )
            token = await create_confirmation_token(self._session, user, self._settings)
        await enqueue_confirmation_email(self._queue, self._settings, user, token)
