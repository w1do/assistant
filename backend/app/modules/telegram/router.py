"""Вебхук Telegram: проверка секрета, идемпотентность и постановка задачи."""

import logging
import secrets as secrets_module
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request
from sqlalchemy.exc import IntegrityError

from app.core.errors import BadRequestError, ForbiddenError, NotFoundError, QueueUnavailableError
from app.core.queue import JobQueue, get_job_queue, safe_enqueue
from app.core.rbac import SessionDep
from app.modules.assistants.models import Assistant
from app.modules.telegram import repository
from app.shared.unit_of_work import UnitOfWork
from app.workers.jobs import JOB_HANDLE_UPDATE

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/telegram", tags=["telegram"])

JobQueueDep = Annotated[JobQueue, Depends(get_job_queue)]

SECRET_HEADER = "x-telegram-bot-api-secret-token"


@router.post("/webhook/{assistant_id}", response_model=None)
async def telegram_webhook(
    assistant_id: UUID,
    request: Request,
    session: SessionDep,
    queue: JobQueueDep,
) -> dict[str, bool]:
    assistant = await session.get(Assistant, assistant_id)
    if assistant is None:
        raise NotFoundError("Ассистент не найден")

    provided_secret = request.headers.get(SECRET_HEADER, "")
    if not assistant.webhook_secret or not secrets_module.compare_digest(
        provided_secret, assistant.webhook_secret
    ):
        raise ForbiddenError("Неверный секрет вебхука")

    if not assistant.is_active:
        return {"ok": True}

    try:
        payload = await request.json()
    except ValueError as exc:
        raise BadRequestError("Тело вебхука должно быть JSON") from exc
    if not isinstance(payload, dict):
        raise BadRequestError("Тело вебхука должно быть объектом")
    update_id = payload.get("update_id")
    if not isinstance(update_id, int):
        raise BadRequestError("В обновлении нет update_id")

    if await repository.is_processed(session, assistant_id, update_id):
        return {"ok": True}

    try:
        async with UnitOfWork(session):
            await repository.mark_processed(session, assistant_id, update_id)
    except IntegrityError:
        return {"ok": True}

    enqueued = await safe_enqueue(queue, JOB_HANDLE_UPDATE, str(assistant_id), payload)
    if not enqueued:
        async with UnitOfWork(session):
            await repository.delete_processed(session, assistant_id, update_id)
        raise QueueUnavailableError()
    return {"ok": True}
