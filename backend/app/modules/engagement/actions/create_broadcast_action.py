"""Создание рассылки: лимит 1/час, получатели по тегу, задача в очередь."""

from datetime import timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.errors import (
    BadRequestError,
    BroadcastRateLimitedError,
    QueueUnavailableError,
)
from app.core.queue import JobQueue, safe_enqueue
from app.modules.assistants.models import Assistant
from app.modules.engagement import repository
from app.modules.engagement.models import Broadcast
from app.modules.users.models import User
from app.shared.enums import BroadcastStatus
from app.shared.time import utcnow
from app.shared.unit_of_work import UnitOfWork
from app.workers.jobs import JOB_SEND_BROADCAST, broadcast_job_id


class CreateBroadcastAction:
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

    async def handle(
        self,
        *,
        assistant: Assistant,
        tag: str | None,
        text: str,
        created_by: User,
    ) -> Broadcast:
        recipients = await repository.tags_for_broadcast(self._session, assistant.id, tag)
        if not recipients:
            raise BadRequestError("Нет получателей: под выбранный тег никто не подходит")
        if self._settings.broadcast_max_per_hour > 0:
            recent = await repository.get_last_active_broadcast(
                self._session,
                assistant.id,
                since=utcnow() - timedelta(hours=1),
            )
            if recent is not None:
                raise BroadcastRateLimitedError(
                    "Рассылка уже запускалась менее часа назад, попробуйте позже"
                )
        async with UnitOfWork(self._session):
            broadcast = await repository.create_broadcast(
                self._session,
                assistant_id=assistant.id,
                tag=tag,
                text=text.strip(),
                created_by_id=created_by.id,
                recipients=recipients,
            )
        # Без задачи рассылка не выполнится никогда: не оставляем её висеть в queued.
        enqueued = await safe_enqueue(
            self._queue,
            JOB_SEND_BROADCAST,
            str(broadcast.id),
            _job_id=broadcast_job_id(str(broadcast.id)),
        )
        if not enqueued:
            broadcast.status = BroadcastStatus.FAILED
            broadcast.finished_at = utcnow()
            await self._session.commit()
            raise QueueUnavailableError(
                "Рассылка не поставлена в очередь и помечена failed, попробуйте позже"
            )
        return broadcast
