"""Регистрация пользователя; первый пользователь пустой БД — super-admin."""

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.errors import ConflictError
from app.core.queue import JobQueue
from app.core.security import hash_password
from app.modules.auth.confirmations import (
    create_confirmation_token,
    enqueue_confirmation_email,
)
from app.modules.users import repository
from app.modules.users.models import User
from app.shared.unit_of_work import UnitOfWork


class RegisterUserAction:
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

    async def handle(self, *, email: str, password: str, full_name: str) -> User:
        if await repository.get_by_email(self._session, email) is not None:
            raise ConflictError("Пользователь с таким email уже зарегистрирован")
        is_first_user = await repository.count_users(self._session) == 0
        confirmation_token: str | None = None
        async with UnitOfWork(self._session):
            user = await repository.create_user(
                self._session,
                email=email,
                password_hash=hash_password(password),
                full_name=full_name,
                is_superadmin=is_first_user,
                is_email_confirmed=is_first_user,
            )
            if not user.is_email_confirmed:
                confirmation_token = await create_confirmation_token(
                    self._session, user, self._settings
                )
        if confirmation_token:
            await enqueue_confirmation_email(self._queue, self._settings, user, confirmation_token)
        return user
