"""Отмена рассылки."""

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ConflictError
from app.modules.engagement.models import Broadcast
from app.shared.enums import BroadcastStatus
from app.shared.time import utcnow
from app.shared.unit_of_work import UnitOfWork


class CancelBroadcastAction:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def handle(self, *, broadcast: Broadcast) -> Broadcast:
        if broadcast.status in {
            BroadcastStatus.DONE,
            BroadcastStatus.FAILED,
            BroadcastStatus.CANCELLED,
        }:
            raise ConflictError("Рассылка уже завершена")
        async with UnitOfWork(self._session):
            broadcast.status = BroadcastStatus.CANCELLED
            broadcast.finished_at = utcnow()
            await self._session.flush()
        return broadcast
