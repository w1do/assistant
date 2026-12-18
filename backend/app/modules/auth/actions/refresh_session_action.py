"""Ротация refresh-токена."""

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import EmailNotConfirmedError, UnauthenticatedError
from app.core.security import hash_token
from app.modules.auth import repository
from app.modules.auth.service import IssuedSession, issue_session
from app.modules.users import repository as users_repository
from app.shared.time import ensure_utc, utcnow
from app.shared.unit_of_work import UnitOfWork


def _invalid_session(message: str) -> UnauthenticatedError:
    return UnauthenticatedError(
        message,
        code="invalid_refresh_token",
    )


class RefreshSessionAction:
    def __init__(self, session: AsyncSession, settings: Settings | None = None) -> None:
        self._session = session
        self._settings = settings

    async def handle(
        self,
        *,
        refresh_token: str,
        user_agent: str | None = None,
        ip: str | None = None,
    ) -> IssuedSession:
        record = await repository.get_by_hash(self._session, hash_token(refresh_token))
        if record is None or record.revoked_at is not None:
            raise _invalid_session("Сессия недействительна, войдите снова")
        if ensure_utc(record.expires_at) <= utcnow():
            raise _invalid_session("Сессия истекла, войдите снова")
        user = await users_repository.get_by_id(self._session, record.user_id)
        if user is None or not user.is_active:
            raise _invalid_session("Сессия недействительна, войдите снова")
        if not user.is_email_confirmed:
            raise EmailNotConfirmedError()

        async with UnitOfWork(self._session):
            await repository.revoke(self._session, record, revoked_at=utcnow())
            return await issue_session(
                self._session,
                user=user,
                remember=record.remember,
                user_agent=user_agent,
                ip=ip,
                settings=self._settings,
            )
