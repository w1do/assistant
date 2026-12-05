"""Fixed-window rate limit на Redis с деградацией без Redis."""

from collections.abc import Awaitable, Callable

from fastapi import Request

from app.core.config import get_settings
from app.core.errors import RateLimitedError
from app.shared.cache import Cache, CacheDep


def client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


async def enforce_rate_limit(
    cache: Cache,
    request: Request,
    action: str,
    *,
    limit: int,
    window_seconds: int,
) -> None:
    """Считает запросы в фиксированном окне; при превышении — 429 rate_limited."""
    if limit <= 0 or window_seconds <= 0:
        return
    key = f"rate:{action}:{client_ip(request)}"
    count = await cache.incr(key, window_seconds)
    if count > limit:
        raise RateLimitedError(details={"retry_after": window_seconds, "limit": limit})


def rate_limit(action: str) -> Callable[[Request, CacheDep], Awaitable[None]]:
    """Фабрика FastAPI-зависимости для конкретного действия."""

    async def dependency(request: Request, cache: CacheDep) -> None:
        settings = get_settings()
        if not settings.rate_limit_enabled:
            return
        await enforce_rate_limit(
            cache,
            request,
            action,
            limit=settings.rate_limit_requests,
            window_seconds=settings.rate_limit_window_seconds,
        )

    return dependency
