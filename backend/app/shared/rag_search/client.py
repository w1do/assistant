"""HTTP-клиент внешней базы знаний rag-search."""

import logging
from collections.abc import Iterable
from typing import Any
from urllib.parse import quote

import httpx

from app.shared.rag_search.base import (
    ExternalCheckResult,
    ExternalKnowledgeClient,
    ExternalKnowledgeHit,
    ExternalSearchResult,
    RagSearchError,
    clean_base_url,
    is_valid_base_url,
)
from app.shared.ssrf import ExternalUrlBlockedError, validate_external_url

logger = logging.getLogger(__name__)

MAX_QUERY_LENGTH = 2000
MIN_LIMIT = 1
MAX_LIMIT = 50

INVALID_URL_MESSAGE = "Некорректный адрес сервиса rag-search"
REDIRECT_MESSAGE = "Сервис rag-search вернул перенаправление"
UNAUTHORIZED_MESSAGE = "Неверный API-ключ"
NOT_FOUND_MESSAGE = "Проект не найден"
TIMEOUT_MESSAGE = "Сервис не ответил вовремя"
UNAVAILABLE_MESSAGE = "Сервис rag-search недоступен"
BAD_RESPONSE_MESSAGE = "Сервис rag-search вернул некорректный ответ"


class RagSearchClient(ExternalKnowledgeClient):
    """Клиент rag-search на httpx.AsyncClient.

    Ключ передаётся только заголовком `X-Api-Key` и не попадает в логи.
    """

    def __init__(
        self,
        *,
        timeout: float = 5.0,
        http_client: httpx.AsyncClient | None = None,
        allowed_hosts: Iterable[str] | None = None,
    ) -> None:
        self._timeout = timeout
        self._allowed_hosts = tuple(allowed_hosts or ())
        if http_client is not None:
            self._client = http_client
            self._owns_client = False
        else:
            self._client = httpx.AsyncClient(timeout=timeout, follow_redirects=False)
            self._owns_client = True

    async def close(self) -> None:
        if self._owns_client:
            await self._client.aclose()

    async def search(
        self,
        *,
        base_url: str,
        api_key: str,
        project_id: str,
        query: str,
        limit: int,
    ) -> ExternalSearchResult:
        base = await _validated_base_url(base_url, allowed_hosts=self._allowed_hosts)
        clean_key = (api_key or "").strip()
        if not clean_key:
            raise RagSearchError("unauthorized", UNAUTHORIZED_MESSAGE)
        clean_query = (query or "").strip()[:MAX_QUERY_LENGTH]
        if not clean_query:
            raise RagSearchError("error", "Пустой поисковый запрос")
        bounded_limit = max(MIN_LIMIT, min(MAX_LIMIT, int(limit)))
        try:
            response = await self._client.post(
                f"{base}/search",
                headers={"X-Api-Key": clean_key},
                json={
                    "project_id": project_id,
                    "query": clean_query,
                    "limit": bounded_limit,
                },
                timeout=self._timeout,
                follow_redirects=False,
            )
        except httpx.TimeoutException as exc:
            logger.warning("rag-search: запрос поиска превысил таймаут (%s)", base)
            raise RagSearchError("timeout", TIMEOUT_MESSAGE) from exc
        except httpx.HTTPError as exc:
            logger.warning("rag-search: сетевая ошибка поиска (%s)", base)
            raise RagSearchError("unavailable", UNAVAILABLE_MESSAGE) from exc
        if response.status_code != 200:
            raise _search_error(response.status_code, base)
        return _parse_search(response, base)

    async def check_connection(
        self,
        *,
        base_url: str,
        api_key: str,
        project_id: str,
    ) -> ExternalCheckResult:
        try:
            return await self._check_connection(
                base_url=base_url,
                api_key=api_key,
                project_id=project_id,
            )
        except Exception as exc:  # проверка не должна ронять запрос
            logger.warning("rag-search: проверка подключения упала (%s)", type(exc).__name__)
            return ExternalCheckResult(
                ok=False,
                status="error",
                message="Не удалось проверить подключение",
            )

    async def _check_connection(
        self,
        *,
        base_url: str,
        api_key: str,
        project_id: str,
    ) -> ExternalCheckResult:
        try:
            base = await _validated_base_url(base_url, allowed_hosts=self._allowed_hosts)
        except RagSearchError as exc:
            return ExternalCheckResult(
                ok=False,
                status=exc.status,
                message=exc.message,
            )
        clean_key = (api_key or "").strip()
        if not clean_key:
            return ExternalCheckResult(
                ok=False,
                status="unauthorized",
                message=UNAUTHORIZED_MESSAGE,
            )
        clean_project = str(project_id or "").strip()
        if not clean_project:
            return ExternalCheckResult(
                ok=False,
                status="not_found",
                message=NOT_FOUND_MESSAGE,
            )
        url = f"{base}/projects/{quote(clean_project, safe='')}"
        try:
            response = await self._client.get(
                url,
                headers={"X-Api-Key": clean_key},
                timeout=self._timeout,
                follow_redirects=False,
            )
        except httpx.TimeoutException:
            logger.warning("rag-search: проверка подключения превысила таймаут (%s)", base)
            return ExternalCheckResult(
                ok=False,
                status="timeout",
                message=TIMEOUT_MESSAGE,
            )
        except httpx.HTTPError:
            logger.warning("rag-search: сетевая ошибка проверки подключения (%s)", base)
            return ExternalCheckResult(
                ok=False,
                status="unavailable",
                message=UNAVAILABLE_MESSAGE,
            )
        if response.status_code == 200:
            return ExternalCheckResult(
                ok=True,
                status="ok",
                message="Подключение установлено",
            )
        if response.status_code in {401, 403}:
            return ExternalCheckResult(
                ok=False,
                status="unauthorized",
                message=UNAUTHORIZED_MESSAGE,
            )
        if response.status_code == 404:
            return ExternalCheckResult(
                ok=False,
                status="not_found",
                message=NOT_FOUND_MESSAGE,
            )
        if 300 <= response.status_code < 400:
            logger.warning(
                "rag-search: проверка подключения вернула перенаправление (%s)",
                base,
            )
            return ExternalCheckResult(
                ok=False,
                status="error",
                message=REDIRECT_MESSAGE,
            )
        if response.status_code >= 500:
            return ExternalCheckResult(
                ok=False,
                status="unavailable",
                message=UNAVAILABLE_MESSAGE,
            )
        logger.warning(
            "rag-search: проверка подключения вернула статус %s (%s)",
            response.status_code,
            base,
        )
        return ExternalCheckResult(
            ok=False,
            status="error",
            message="Сервис rag-search вернул ошибку",
        )


async def _validated_base_url(value: str, *, allowed_hosts: Iterable[str] = ()) -> str:
    if not is_valid_base_url(value):
        raise RagSearchError("invalid_url", INVALID_URL_MESSAGE)
    try:
        validated = await validate_external_url(value, allowed_hosts=allowed_hosts)
    except ExternalUrlBlockedError as exc:
        raise RagSearchError("invalid_url", exc.message) from exc
    cleaned = clean_base_url(validated)
    assert cleaned is not None
    return cleaned


def _search_error(status_code: int, base: str) -> RagSearchError:
    logger.warning("rag-search: поиск вернул статус %s (%s)", status_code, base)
    if status_code in {401, 403}:
        return RagSearchError("unauthorized", UNAUTHORIZED_MESSAGE)
    if status_code == 404:
        return RagSearchError("not_found", NOT_FOUND_MESSAGE)
    if 300 <= status_code < 400:
        return RagSearchError("error", REDIRECT_MESSAGE)
    if status_code >= 500:
        return RagSearchError("unavailable", UNAVAILABLE_MESSAGE)
    return RagSearchError("error", "Сервис rag-search вернул ошибку")


def _parse_search(response: httpx.Response, base: str) -> ExternalSearchResult:
    try:
        data = response.json()
    except ValueError as exc:
        logger.warning("rag-search: некорректный JSON ответа поиска (%s)", base)
        raise RagSearchError("error", BAD_RESPONSE_MESSAGE) from exc
    if not isinstance(data, dict):
        raise RagSearchError("error", BAD_RESPONSE_MESSAGE)
    raw_hits = data.get("hits")
    if raw_hits is None:
        raw_hits = []
    if not isinstance(raw_hits, list):
        raise RagSearchError("error", BAD_RESPONSE_MESSAGE)
    hits: list[ExternalKnowledgeHit] = []
    for item in raw_hits:
        if not isinstance(item, dict):
            continue
        hits.append(
            ExternalKnowledgeHit(
                source_id=str(item.get("source_id") or ""),
                title=str(item.get("title") or ""),
                version=_optional_str(item.get("version")),
                text=str(item.get("text") or ""),
                score=_safe_float(item.get("score")),
                locator=item.get("locator"),
            )
        )
    warning = data.get("warning")
    return ExternalSearchResult(
        hits=hits,
        warning=warning if isinstance(warning, str) and warning.strip() else None,
    )


def _optional_str(value: Any) -> str | None:
    if value is None:
        return None
    return str(value)


def _safe_float(value: Any) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0
