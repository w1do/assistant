"""Очередь фоновых задач: arq в проде, заглушка — без Redis."""

import logging
from typing import Any, Protocol

from fastapi import Request

logger = logging.getLogger(__name__)


class JobQueue(Protocol):
    """Минимальный интерфейс постановки задач."""

    async def enqueue(self, job: str, *args: Any, **kwargs: Any) -> None: ...


class ArqJobQueue:
    def __init__(self, pool: Any) -> None:
        self._pool = pool

    async def enqueue(self, job: str, *args: Any, **kwargs: Any) -> None:
        await self._pool.enqueue_job(job, *args, **kwargs)


class NullJobQueue:
    """Очередь-заглушка: Redis недоступен, задача не выполняется."""

    async def enqueue(self, job: str, *args: Any, **kwargs: Any) -> None:
        logger.warning("Очередь недоступна, задача %s пропущена", job)


async def safe_enqueue(queue: JobQueue | None, job: str, *args: Any, **kwargs: Any) -> None:
    """Постановка задачи не должна ронять запрос: сбой Redis только логируется."""
    if queue is None:
        return
    try:
        await queue.enqueue(job, *args, **kwargs)
    except Exception:  # Redis может отказать в любой момент
        logger.warning("Не удалось поставить задачу %s в очередь", job)


def get_job_queue(request: Request) -> JobQueue:
    """Зависимость FastAPI: очередь задач из состояния приложения."""
    return request.app.state.job_queue
