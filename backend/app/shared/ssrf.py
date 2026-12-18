"""Проверка адресов внешних сервисов для защиты от SSRF."""

import asyncio
import ipaddress
import socket
from collections.abc import Iterable
from urllib.parse import urlsplit

from app.core.errors import ValidationFailedError

INVALID_URL_MESSAGE = "Некорректный адрес внешнего сервиса"
HTTPS_REQUIRED_MESSAGE = "Адрес внешнего сервиса должен работать по https"
USERINFO_FORBIDDEN_MESSAGE = "Адрес внешнего сервиса не должен содержать логин и пароль"
BLOCKED_ADDRESS_MESSAGE = "Адрес внешнего сервиса указывает на недоступную сеть"
DNS_FAILURE_MESSAGE = "Не удалось проверить адрес внешнего сервиса"


class ExternalUrlBlockedError(ValidationFailedError):
    """Адрес внешнего сервиса не прошёл проверку безопасности."""

    default_message = INVALID_URL_MESSAGE


async def validate_external_url(
    value: str | None,
    *,
    allowed_hosts: Iterable[str] | None = None,
) -> str:
    """Проверяет https-адрес внешнего сервиса и возвращает его без пробелов по краям."""
    cleaned = (value or "").strip()
    if not cleaned:
        raise ExternalUrlBlockedError(INVALID_URL_MESSAGE)
    hostname, port = _parse_url(cleaned)
    if hostname in _normalized_hosts(allowed_hosts):
        return cleaned
    try:
        address = ipaddress.ip_address(hostname)
    except ValueError:
        await _ensure_global_hostname(hostname, port)
    else:
        _ensure_global_address(address)
    return cleaned


def _parse_url(value: str) -> tuple[str, int]:
    if any(char.isspace() for char in value) or "\\" in value:
        raise ExternalUrlBlockedError(INVALID_URL_MESSAGE)
    try:
        parsed = urlsplit(value)
        port = parsed.port
        hostname = parsed.hostname
        username = parsed.username
        password = parsed.password
    except ValueError as exc:
        raise ExternalUrlBlockedError(INVALID_URL_MESSAGE) from exc
    if not parsed.scheme:
        raise ExternalUrlBlockedError(INVALID_URL_MESSAGE)
    if parsed.scheme.lower() != "https":
        raise ExternalUrlBlockedError(HTTPS_REQUIRED_MESSAGE)
    if username is not None or password is not None or "@" in parsed.netloc:
        raise ExternalUrlBlockedError(USERINFO_FORBIDDEN_MESSAGE)
    if not hostname:
        raise ExternalUrlBlockedError(INVALID_URL_MESSAGE)
    return hostname.lower(), port if port is not None else 443


def _normalized_hosts(allowed_hosts: Iterable[str] | None) -> set[str]:
    return {host.strip().lower() for host in (allowed_hosts or ()) if host.strip()}


async def _ensure_global_hostname(hostname: str, port: int) -> None:
    loop = asyncio.get_running_loop()
    try:
        infos = await loop.getaddrinfo(hostname, port, type=socket.SOCK_STREAM)
    except (OSError, UnicodeError) as exc:
        raise ExternalUrlBlockedError(DNS_FAILURE_MESSAGE) from exc
    if not infos:
        raise ExternalUrlBlockedError(DNS_FAILURE_MESSAGE)
    for info in infos:
        try:
            raw = str(info[4][0])
        except (IndexError, TypeError) as exc:
            raise ExternalUrlBlockedError(DNS_FAILURE_MESSAGE) from exc
        if "%" in raw:
            raw = raw.split("%", 1)[0]
        try:
            address = ipaddress.ip_address(raw)
        except ValueError as exc:
            raise ExternalUrlBlockedError(BLOCKED_ADDRESS_MESSAGE) from exc
        _ensure_global_address(address)


def _ensure_global_address(
    address: ipaddress.IPv4Address | ipaddress.IPv6Address,
) -> None:
    if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped is not None:
        address = address.ipv4_mapped
    if (
        not address.is_global
        or address.is_private
        or address.is_loopback
        or address.is_link_local
        or address.is_multicast
        or address.is_reserved
        or address.is_unspecified
    ):
        raise ExternalUrlBlockedError(BLOCKED_ADDRESS_MESSAGE)
