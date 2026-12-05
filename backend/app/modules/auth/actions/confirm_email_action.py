"""Подтверждение email по одноразовому токену."""

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import BadRequestError, ConflictError, NotFoundError
from app.core.security import hash_token
from app.modules.auth import repository
from app.modules.users.models import User
from app.shared.time import ensure_utc, utcnow
from app.shared.unit_of_work import UnitOfWork


class ConfirmEmailAction:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def handle(self, *, token: str) -> User:
        record = await repository.get_confirmation_token(self._session, hash_token(token))
        if record is None:
            raise NotFoundError("Ссылка подтверждения недействительна")
        if record.used_at is not None:
            raise ConflictError("Ссылка подтверждения уже использована")
        if ensure_utc(record.expires_at) <= utcnow():
            raise BadRequestError("Срок действия ссылки подтверждения истёк")
        user = await self._session.get(User, record.user_id)
        if user is None:
            raise NotFoundError("Пользователь не найден")
        async with UnitOfWork(self._session):
            user.is_email_confirmed = True
            record.used_at = utcnow()
            await self._session.flush()
        return user
