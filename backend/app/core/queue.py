"""Очередь фоновых задач: arq в проде, заглушка — без Redis."""

import logging
from typing import Any, Protocol

from fastapi import Request

logger = logging.getLogger(__name__)


class JobQueue(Protocol):
    """Минимальный интерфейс постановки задач."""

    async def enqueue(self, job: str, *args: Any, **kwargs: Any) -> bool: ...


class ArqJobQueue:
    def __init__(self, pool: Any) -> None:
        self._pool = pool

    async def enqueue(self, job: str, *args: Any, **kwargs: Any) -> bool:
        """False, если arq отказался брать задачу: такой job уже стоит в очереди."""
        return await self._pool.enqueue_job(job, *args, **kwargs) is not None


class NullJobQueue:
    """Очередь-заглушка: Redis недоступен, задача не выполнена."""

    async def enqueue(self, job: str, *args: Any, **kwargs: Any) -> bool:
        logger.warning("Очередь недоступна, задача %s пропущена", job)
        return False


async def safe_enqueue(queue: JobQueue | None, job: str, *args: Any, **kwargs: Any) -> bool:
    """Постановка задачи не должна ронять запрос: сбой Redis только логируется.

    Возвращает False, если задача не встала в очередь: вызывающий решает,
    откатывать действие или сообщать об ошибке.
    """
    if queue is None:
        logger.warning("Очередь не настроена, задача %s пропущена", job)
        return False
    try:
        enqueued = await queue.enqueue(job, *args, **kwargs)
    except Exception as exc:  # Redis может отказать в любой момент
        logger.warning("Не удалось поставить задачу %s в очередь: %s", job, exc, exc_info=True)
        return False
    return bool(enqueued)


def get_job_queue(request: Request) -> JobQueue:
    """Зависимость FastAPI: очередь задач из состояния приложения."""
    return request.app.state.job_queue
