"""Клиент LLM-шлюза OpenCode Go, эмбеддинги и тегирование."""

from app.shared.llm.base import Embedder
from app.shared.llm.client import OpenCodeGoClient, OpenCodeGoEmbedder
from app.shared.llm.resolver import LLMCredentials, resolve_llm_credentials
from app.shared.llm.tagging import tag_text

__all__ = [
    "Embedder",
    "LLMCredentials",
    "OpenCodeGoClient",
    "OpenCodeGoEmbedder",
    "resolve_llm_credentials",
    "tag_text",
]
