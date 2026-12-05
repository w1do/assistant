"""Выход: отзыв refresh-сессии."""

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import hash_token
from app.modules.auth import repository
from app.shared.time import utcnow
from app.shared.unit_of_work import UnitOfWork


class LogoutSessionAction:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def handle(self, *, refresh_token: str | None) -> None:
        if not refresh_token:
            return
        record = await repository.get_by_hash(self._session, hash_token(refresh_token))
        if record is None or record.revoked_at is not None:
            return
        async with UnitOfWork(self._session):
            await repository.revoke(self._session, record, revoked_at=utcnow())
