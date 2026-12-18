"""Сборка FastAPI-приложения."""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from arq import create_pool
from arq.connections import RedisSettings
from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.db import dispose_engine, get_session
from app.core.errors import register_exception_handlers
from app.core.logging import configure_logging
from app.core.middleware import SecurityMiddleware
from app.core.modules import loader as modules_loader
from app.core.modules import runtime as modules_runtime
from app.core.modules.registry import module_store
from app.core.modules.router import router as modules_router
from app.core.queue import ArqJobQueue, NullJobQueue
from app.modules.assistants.router import router as assistants_router
from app.modules.audit.router import admin_router as audit_admin_router
from app.modules.audit.router import router as audit_router
from app.modules.auth.router import router as auth_router
from app.modules.billing.admin_router import router as billing_admin_router
from app.modules.billing.router import router as billing_router
from app.modules.chat.router import router as chat_router
from app.modules.engagement.router import router as engagement_router
from app.modules.knowledge.router import router as knowledge_router
from app.modules.leads.router import router as leads_router
from app.modules.public_api.panel_router import router as api_keys_router
from app.modules.public_api.router import router as public_api_router
from app.modules.scenarios.router import router as scenarios_router
from app.modules.telegram.router import router as telegram_router
from app.modules.workspaces.router import invites_router
from app.modules.workspaces.router import router as workspaces_router
from app.shared.cache import NullCache, create_cache
from app.shared.rag_search.deps import close_rag_search_client
from app.shared.vector.deps import close_vector_store

logger = logging.getLogger(__name__)

API_V1_PREFIX = "/api/v1"

OPENAPI_DESCRIPTION = """
Платформа AI-ассистентов: панель управления, Telegram-боты и публичный API.

Публичный API ассистента (`/api/v1/public/*`) авторизуется ключом ассистента:
`Authorization: Bearer ast_…`. Коды ошибок публичного API:

- `400` — некорректный запрос или LLM не настроен;
- `401` — ключ не передан, неизвестен или отозван;
- `402` — баланс аккаунта исчерпан, пополните баланс;
- `403` — ключ выдан другому ассистенту;
- `404` — задача по `task_id` не найдена или истёк её срок жизни;
- `422` — ошибка валидации полей запроса;
- `502` — LLM-провайдер недоступен, списание не производится.
"""

OPENAPI_TAGS = [
    {"name": "health", "description": "Проверка доступности API и базы данных"},
    {"name": "auth", "description": "Регистрация, вход и сессии пользователей панели"},
    {"name": "workspaces", "description": "Проекты (аккаунты) и их настройки"},
    {"name": "assistants", "description": "Карточка ассистента и его Telegram-бот"},
    {
        "name": "assistant-api-keys",
        "description": "Ключ доступа к публичному API ассистента: генерация, отзыв, перевыпуск",
    },
    {
        "name": "assistant-public-api",
        "description": "Публичный API ассистента для сторонних сервисов (Авито, MAX и др.)",
    },
    {"name": "chat", "description": "Тест-чат панели и логи запросов к ассистенту"},
    {"name": "billing", "description": "Баланс аккаунта, транзакции и промокоды в панели"},
    {"name": "admin", "description": "Админ-API супер-администратора: цена запроса и аккаунты"},
    {"name": "knowledge", "description": "База знаний ассистента"},
    {"name": "scenarios", "description": "Конструктор сценариев ответов"},
    {"name": "telegram", "description": "Вебхук Telegram"},
    {"name": "engagement", "description": "Пользователи ботов, теги и рассылки"},
    {"name": "leads", "description": "Заявки клиентов: список, решение и повторная отправка"},
    {"name": "modules", "description": "Каталог модулей, установка и включение у ассистента"},
    {"name": "audit", "description": "Журнал действий: роли, ключи API, биллинг и модули"},
]


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    configure_logging(
        logging.getLevelNamesMapping()[settings.log_level],
        settings.log_format,
    )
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
    app.state.redis_client = redis_client
    yield
    if pool is not None:
        await pool.aclose()
    await cache.close()
    if redis_client is not None:
        await redis_client.aclose()
    await close_vector_store()
    await close_rag_search_client()
    await dispose_engine()


def create_app() -> FastAPI:
    settings = get_settings()
    configure_logging(
        logging.getLevelNamesMapping()[settings.log_level],
        settings.log_format,
    )
    media_root = Path(settings.media_root)
    media_root.mkdir(parents=True, exist_ok=True)
    avatars_root = media_root / "avatars"
    avatars_root.mkdir(parents=True, exist_ok=True)

    app = FastAPI(
        title="Telegram AI Assistants Platform",
        version="0.4.0",
        description=OPENAPI_DESCRIPTION,
        openapi_tags=OPENAPI_TAGS,
        lifespan=lifespan,
    )
    app.state.job_queue = NullJobQueue()
    app.state.cache = NullCache()
    app.state.redis_client = None
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.frontend_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.add_middleware(SecurityMiddleware)
    register_exception_handlers(app)
    app.mount("/media/avatars", StaticFiles(directory=avatars_root), name="media")

    @app.get(f"{API_V1_PREFIX}/health", tags=["health"], response_model=None)
    async def health(session: AsyncSession = Depends(get_session)) -> Any:
        try:
            await session.execute(text("SELECT 1"))
        except Exception:  # healthcheck не должен падать исключением
            logger.warning("Healthcheck: база данных недоступна")
            return JSONResponse(status_code=503, content={"status": "degraded", "db": "error"})
        return {"status": "ok", "db": "ok"}

    @app.get(f"{API_V1_PREFIX}/live", tags=["health"], response_model=None)
    async def live() -> Any:
        return {"status": "ok"}

    @app.get(f"{API_V1_PREFIX}/ready", tags=["health"], response_model=None)
    async def ready(
        request: Request,
        session: AsyncSession = Depends(get_session),
    ) -> Any:
        db_status = "ok"
        try:
            await session.execute(text("SELECT 1"))
        except Exception:
            db_status = "error"
            logger.warning("Readiness: база данных недоступна")
        redis_status = "skipped"
        redis_client = getattr(request.app.state, "redis_client", None)
        if get_settings().redis_url and redis_client is not None:
            try:
                await redis_client.ping()
                redis_status = "ok"
            except Exception:
                redis_status = "error"
                logger.warning("Readiness: Redis недоступен")
        content = {"db": db_status, "redis": redis_status}
        if db_status == "ok" and redis_status != "error":
            return {"status": "ok", **content}
        return JSONResponse(
            status_code=503,
            content={"status": "degraded", **content},
        )

    app.include_router(auth_router)
    app.include_router(workspaces_router)
    app.include_router(invites_router)
    app.include_router(assistants_router)
    app.include_router(chat_router)
    app.include_router(knowledge_router)
    app.include_router(scenarios_router)
    app.include_router(telegram_router)
    app.include_router(engagement_router)
    app.include_router(leads_router)
    app.include_router(billing_router)
    app.include_router(billing_admin_router)
    app.include_router(audit_router)
    app.include_router(audit_admin_router)
    app.include_router(api_keys_router)
    app.include_router(public_api_router)
    app.include_router(modules_router)
    _mount_module_routers(app)
    return app


def _mount_module_routers(app: FastAPI) -> None:
    """Монтирует маршруты известных локально и в кэше модулей.

    Доступность решает guard по базе: модуль должен быть установлен на проект, а для
    маршрутов ассистента — включён тумблером. Новые версии, скачанные после старта,
    требуют перезапуска процесса: маршруты монтируются один раз.
    """
    modules_loader.ensure_modules_loaded()
    api_prefix = f"{API_V1_PREFIX}/workspaces/{{workspace_id}}"
    for module in module_store.modules():
        if module.panel_router is not None:
            app.include_router(
                module.panel_router,
                prefix=(f"{api_prefix}/assistants/{{assistant_id}}/modules/{module.key}"),
                dependencies=[Depends(modules_runtime.require_module_enabled(module.key))],
            )
        if module.workspace_router is not None:
            app.include_router(
                module.workspace_router,
                prefix=f"{api_prefix}/modules/{module.key}",
                dependencies=[Depends(modules_runtime.require_module_installed(module.key))],
            )
        if module.public_router is not None:
            app.include_router(
                module.public_router,
                prefix=f"{API_V1_PREFIX}/public/modules/{module.key}",
                dependencies=[Depends(modules_runtime.require_module_enabled_for_api(module.key))],
            )


app = create_app()
