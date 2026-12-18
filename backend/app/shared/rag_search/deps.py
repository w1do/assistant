"""FastAPI-зависимости клиента внешней базы знаний rag-search."""

from functools import lru_cache
from typing import Annotated

from fastapi import Depends

from app.core.config import get_settings
from app.shared.rag_search.base import ExternalKnowledgeClient
from app.shared.rag_search.client import RagSearchClient


@lru_cache
def _rag_search_client() -> RagSearchClient:
    settings = get_settings()
    return RagSearchClient(
        timeout=settings.rag_search_timeout_seconds,
        allowed_hosts=settings.external_kb_allowed_hosts,
    )


def get_rag_search_client() -> ExternalKnowledgeClient:
    return _rag_search_client()


async def close_rag_search_client() -> None:
    if _rag_search_client.cache_info().currsize:
        await _rag_search_client().close()
        _rag_search_client.cache_clear()


RagSearchClientDep = Annotated[ExternalKnowledgeClient, Depends(get_rag_search_client)]
