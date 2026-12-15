"""Контракт клиента внешней базы знаний rag-search."""

from dataclasses import dataclass
from typing import Any, Protocol
from urllib.parse import urlsplit


@dataclass(frozen=True)
class ExternalKnowledgeHit:
    """Фрагмент, найденный во внешней базе знаний."""

    source_id: str
    title: str
    version: str | None
    text: str
    score: float
    locator: Any = None


@dataclass(frozen=True)
class ExternalSearchResult:
    hits: list[ExternalKnowledgeHit]
    warning: str | None = None


@dataclass(frozen=True)
class ExternalCheckResult:
    ok: bool
    status: str
    message: str


class RagSearchError(Exception):
    """Сбой обращения к rag-search: статус для логов и русский текст для ответа."""

    def __init__(self, status: str, message: str) -> None:
        self.status = status
        self.message = message
        super().__init__(message)


class ExternalKnowledgeClient(Protocol):
    """Протокол клиента внешней базы знаний."""

    async def search(
        self,
        *,
        base_url: str,
        api_key: str,
        project_id: str,
        query: str,
        limit: int,
    ) -> ExternalSearchResult: ...

    async def check_connection(
        self,
        *,
        base_url: str,
        api_key: str,
        project_id: str,
    ) -> ExternalCheckResult: ...


def clean_base_url(value: str | None) -> str | None:
    """Адрес сервиса без пробелов по краям и хвостового слэша."""
    if value is None:
        return None
    cleaned = value.strip().rstrip("/")
    return cleaned or None


def is_valid_base_url(value: str | None) -> bool:
    """Адрес rag-search: только http/https с непустым хостом."""
    cleaned = clean_base_url(value)
    if not cleaned or any(char.isspace() for char in cleaned):
        return False
    try:
        parsed = urlsplit(cleaned)
        _ = parsed.port
    except ValueError:
        return False
    return parsed.scheme in {"http", "https"} and bool(parsed.hostname)
