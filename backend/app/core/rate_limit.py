"""Fixed-window rate limit на Redis с деградацией без Redis."""

from collections.abc import Awaitable, Callable, Sequence
from functools import lru_cache
from ipaddress import IPv4Address, IPv4Network, IPv6Address, IPv6Network, ip_address, ip_network
from uuid import UUID

from fastapi import Request

from app.core.config import get_settings
from app.core.errors import RateLimitedError
from app.shared.cache import Cache, CacheDep

IPAddress = IPv4Address | IPv6Address
IPNetwork = IPv4Network | IPv6Network
PUBLIC_API_RATE_LIMIT_WINDOW_SECONDS = 60


@lru_cache(maxsize=32)
def _parse_trusted_networks(cidrs: tuple[str, ...]) -> tuple[IPNetwork, ...]:
    """Разбирает доверенные сети один раз на набор CIDR из настроек."""
    networks: list[IPNetwork] = []
    for cidr in cidrs:
        try:
            networks.append(ip_network(cidr.strip(), strict=False))
        except ValueError:
            continue
    return tuple(networks)


def _parse_ip(value: str) -> IPAddress | None:
    try:
        return ip_address(value.strip())
    except ValueError:
        return None


def resolve_client_ip(
    peer: str | None,
    forwarded_headers: Sequence[str] | str | None,
    trusted_networks: Sequence[str],
) -> str:
    """IP клиента по цепочке X-Forwarded-For с учётом доверенных прокси.

    Peer не из доверенных сетей или пустой список сетей определяет адрес сам:
    заголовок X-Forwarded-For от таких клиентов не используется.
    """
    networks = _parse_trusted_networks(tuple(trusted_networks or ()))
    peer_raw = (peer or "").strip()
    peer_address = _parse_ip(peer_raw) if peer_raw else None
    peer_value = str(peer_address) if peer_address is not None else (peer_raw or "unknown")
    if not networks or peer_address is None or not _is_trusted(peer_address, networks):
        return peer_value
    if isinstance(forwarded_headers, str):
        headers: Sequence[str] = [forwarded_headers]
    else:
        headers = forwarded_headers or ()
    current = peer_value
    for header in reversed(headers):
        for raw in reversed(header.split(",")):
            address = _parse_ip(raw)
            if address is None:
                return current
            if _is_trusted(address, networks):
                current = str(address)
                continue
            return str(address)
    return current


def _is_trusted(address: IPAddress, networks: tuple[IPNetwork, ...]) -> bool:
    return any(address in network for network in networks)


def client_ip(request: Request) -> str:
    """IP клиента запроса с разбором доверенной цепочки прокси."""
    peer = request.client.host if request.client else None
    return resolve_client_ip(
        peer,
        request.headers.getlist("x-forwarded-for"),
        get_settings().trusted_proxy_networks,
    )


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


async def enforce_api_key_rate_limit(
    cache: Cache,
    *,
    api_key_id: str | UUID,
    action: str,
    limit: int,
    window_seconds: int = PUBLIC_API_RATE_LIMIT_WINDOW_SECONDS,
) -> None:
    """Fixed-window лимит публичного API по идентификатору ключа."""
    if not get_settings().rate_limit_enabled or limit <= 0 or window_seconds <= 0:
        return
    key = f"rate:public_api:{action}:{api_key_id}"
    if await cache.incr(key, window_seconds) > limit:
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
