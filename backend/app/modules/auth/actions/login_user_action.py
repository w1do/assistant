"""Вход по email и паролю."""

from functools import lru_cache

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import EmailNotConfirmedError, UnauthenticatedError
from app.core.security import hash_password, verify_password
from app.modules.auth.service import IssuedSession, issue_session
from app.modules.users import repository
from app.shared.unit_of_work import UnitOfWork


@lru_cache
def _dummy_hash() -> str:
    """Хеш-заглушка: проверка пароля для несуществующего email занимает то же время."""
    return hash_password("dummy-password-for-timing")


class LoginUserAction:
    def __init__(self, session: AsyncSession, settings: Settings | None = None) -> None:
        self._session = session
        self._settings = settings

    async def handle(
        self,
        *,
        email: str,
        password: str,
        remember_me: bool,
        user_agent: str | None = None,
        ip: str | None = None,
    ) -> IssuedSession:
        user = await repository.get_by_email(self._session, email)
        if user is None:
            verify_password(password, _dummy_hash())
            raise UnauthenticatedError("Неверный email или пароль")
        if not verify_password(password, user.password_hash):
            raise UnauthenticatedError("Неверный email или пароль")
        if not user.is_active:
            raise UnauthenticatedError("Учётная запись отключена")
        if not user.is_email_confirmed:
            raise EmailNotConfirmedError()
        async with UnitOfWork(self._session):
            return await issue_session(
                self._session,
                user=user,
                remember=remember_me,
                user_agent=user_agent,
                ip=ip,
                settings=self._settings,
            )
