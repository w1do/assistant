"""Клиент внешней базы знаний rag-search."""

from app.shared.rag_search.base import (
    ExternalCheckResult,
    ExternalKnowledgeClient,
    ExternalKnowledgeHit,
    ExternalSearchResult,
    RagSearchError,
)
from app.shared.rag_search.client import RagSearchClient

__all__ = [
    "ExternalCheckResult",
    "ExternalKnowledgeClient",
    "ExternalKnowledgeHit",
    "ExternalSearchResult",
    "RagSearchClient",
    "RagSearchError",
]
