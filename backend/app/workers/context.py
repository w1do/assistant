"""Контекст arq-воркера: зависимости, которые в тестах подменяются фейками."""

from collections.abc import Callable
from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

import app.core.models  # noqa: F401 — регистрирует все таблицы в Base.metadata
from app.core.config import Settings, get_settings
from app.core.db import get_sessionmaker
from app.core.queue import ArqJobQueue, JobQueue, NullJobQueue
from app.modules.telegram.client import TelegramClient, TelegramClientProtocol
from app.modules.telegram.deps import TelegramClientFactory
from app.shared.cache import Cache, NullCache, RedisCache
from app.shared.email import EmailSender, get_email_sender
from app.shared.llm.base import ChatModel, Embedder
from app.shared.llm.deps import (
    ChatClientFactory,
    build_chat_client_factory,
    build_embedder_factory,
    build_tagging_client_factory,
)
from app.shared.llm.resolver import LLMCredentials
from app.shared.rag_search.base import ExternalKnowledgeClient
from app.shared.rag_search.deps import get_rag_search_client
from app.shared.vector.base import VectorStore
from app.shared.vector.qdrant_store import QdrantVectorStore


@dataclass
class WorkerDeps:
    """Всё внешнее для фоновых задач; в тестах подменяется фейками."""

    session_factory: async_sessionmaker[AsyncSession]
    embedder_factory: Callable[[LLMCredentials], Embedder]
    chat_client_factory: ChatClientFactory
    tagging_client_factory: Callable[[], ChatModel]
    vector_store: VectorStore
    email_sender: EmailSender
    telegram_factory: TelegramClientFactory
    cache: Cache
    job_queue: JobQueue | None
    external_knowledge_client: ExternalKnowledgeClient | None = None


def build_telegram_factory(settings: Settings) -> TelegramClientFactory:
    def factory(token: str) -> TelegramClientProtocol:
        return TelegramClient(token, base_url=settings.telegram_api_base_url)

    return factory


def build_worker_deps(settings: Settings | None = None, redis_client=None) -> WorkerDeps:
    config = settings or get_settings()
    if redis_client is not None:
        cache: Cache = RedisCache(redis_client)
        job_queue: JobQueue = ArqJobQueue(redis_client)
    else:
        cache = NullCache()
        job_queue = NullJobQueue()
    return WorkerDeps(
        session_factory=get_sessionmaker(),
        embedder_factory=build_embedder_factory(config),
        chat_client_factory=build_chat_client_factory(config),
        tagging_client_factory=build_tagging_client_factory(config),
        vector_store=QdrantVectorStore(config),
        email_sender=get_email_sender(config),
        telegram_factory=build_telegram_factory(config),
        cache=cache,
        job_queue=job_queue,
        external_knowledge_client=get_rag_search_client(),
    )
