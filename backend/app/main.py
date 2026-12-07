"""Сборка FastAPI-приложения."""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from arq import create_pool
from arq.connections import RedisSettings
from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.db import dispose_engine, get_session
from app.core.errors import register_exception_handlers
from app.core.logging import configure_logging
from app.core.queue import ArqJobQueue, NullJobQueue
from app.modules.assistants.router import router as assistants_router
from app.modules.auth.router import router as auth_router
from app.modules.chat.router import router as chat_router
from app.modules.engagement.router import router as engagement_router
from app.modules.knowledge.router import router as knowledge_router
from app.modules.scenarios.router import router as scenarios_router
from app.modules.telegram.router import router as telegram_router
from app.modules.workspaces.router import invites_router
from app.modules.workspaces.router import router as workspaces_router
from app.shared.cache import NullCache, create_cache
from app.shared.vector.deps import close_vector_store

logger = logging.getLogger(__name__)

API_V1_PREFIX = "/api/v1"


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    configure_logging()
    settings = get_settings()
    logger.info("Запуск API: env=%s", settings.app_env)
    pool = None
    try:
        pool = await create_pool(RedisSettings.from_dsn(settings.redis_url))
        app.state.job_queue = ArqJobQueue(pool)
    except Exception:  # Redis может быть недоступен локально
        logger.warning("Redis недоступен: фоновые задачи отключены")
        app.state.job_queue = NullJobQueue()
    app.state.cache = NullCache()
    cache, redis_client = await create_cache(settings.redis_url)
    app.state.cache = cache
    yield
    if pool is not None:
        await pool.aclose()
    await cache.close()
    if redis_client is not None:
        await redis_client.aclose()
    await close_vector_store()
    await dispose_engine()


def create_app() -> FastAPI:
    settings = get_settings()
    configure_logging()
    media_root = Path(settings.media_root)
    media_root.mkdir(parents=True, exist_ok=True)

    app = FastAPI(
        title="Telegram AI Assistants Platform",
        version="0.3.0",
        lifespan=lifespan,
    )
    app.state.job_queue = NullJobQueue()
    app.state.cache = NullCache()
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.frontend_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    register_exception_handlers(app)
    app.mount("/media", StaticFiles(directory=media_root), name="media")

    @app.get(f"{API_V1_PREFIX}/health", tags=["health"], response_model=None)
    async def health(session: AsyncSession = Depends(get_session)) -> Any:
        try:
            await session.execute(text("SELECT 1"))
        except Exception:  # healthcheck не должен падать исключением
            logger.warning("Healthcheck: база данных недоступна")
            return JSONResponse(status_code=503, content={"status": "degraded", "db": "error"})
        return {"status": "ok", "db": "ok"}

    app.include_router(auth_router)
    app.include_router(workspaces_router)
    app.include_router(invites_router)
    app.include_router(assistants_router)
    app.include_router(chat_router)
    app.include_router(knowledge_router)
    app.include_router(scenarios_router)
    app.include_router(telegram_router)
    app.include_router(engagement_router)
    return app


app = create_app()
