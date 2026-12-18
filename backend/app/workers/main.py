"""Настройки arq-воркера: письма и индексация документов."""

import logging
from typing import ClassVar

from arq import cron
from arq.connections import RedisSettings

from app.core.config import get_settings
from app.core.db import dispose_engine
from app.core.logging import configure_logging
from app.core.modules import loader as modules_loader
from app.core.modules.registry import module_store
from app.shared.rag_search.deps import close_rag_search_client
from app.shared.vector.qdrant_store import QdrantVectorStore
from app.workers.context import build_worker_deps
from app.workers.tasks import (
    cleanup_expired_tokens,
    fail_stale_api_tasks,
    handle_update,
    index_document,
    process_api_request,
    reactivation_job,
    recover_stale_broadcasts,
    send_broadcast,
    send_confirmation_email,
    send_invite_email,
    tag_bot_user,
)

logger = logging.getLogger(__name__)

# Задачи модулей регистрируются при старте реестра: WorkerSettings собирает их ниже.
modules_loader.ensure_modules_loaded()


async def startup(ctx: dict) -> None:
    settings = get_settings()
    configure_logging(
        logging.getLevelNamesMapping()[settings.log_level],
        settings.log_format,
    )
    ctx["deps"] = build_worker_deps(redis_client=ctx.get("redis"))
    logger.info("arq worker запущен")


async def shutdown(ctx: dict) -> None:
    deps = ctx.get("deps")
    if deps is not None and isinstance(deps.vector_store, QdrantVectorStore):
        await deps.vector_store.close()
    await close_rag_search_client()
    await dispose_engine()
    logger.info("arq worker остановлен")


def redis_settings() -> RedisSettings:
    return RedisSettings.from_dsn(get_settings().redis_url)


class WorkerSettings:
    functions: ClassVar[list] = [
        send_invite_email,
        send_confirmation_email,
        index_document,
        handle_update,
        process_api_request,
        tag_bot_user,
        send_broadcast,
        *module_store.arq_functions(),
    ]
    cron_jobs: ClassVar[list] = [
        cron(cleanup_expired_tokens, minute=5),
        cron(reactivation_job, minute=15),
        # Зависшие рассылки: queued/sending без движения дольше broadcast_stale_minutes
        cron(recover_stale_broadcasts, minute=set(range(0, 60, 5))),
        # Зависшие задачи API: pending/processing дольше api_task_ttl_minutes
        cron(fail_stale_api_tasks, minute=set(range(0, 60, 5))),
        *module_store.cron_jobs(),
    ]
    on_startup = startup
    on_shutdown = shutdown
    redis_settings = redis_settings()
    job_timeout = 600
    max_tries = 3
