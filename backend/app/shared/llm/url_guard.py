"""Проверка LLM-URL Workspace на приватные и локальные адреса (SSRF).

Проверка best-effort: DNS резолвится один раз при сохранении настроек. Клиент
при самом запросе адрес повторно не резолвит, поэтому проверка не защищает
от DNS rebinding между сохранением и запросом.
"""

import ipaddress
import socket
from urllib.parse import urlsplit

from app.core.errors import ValidationFailedError

_LOCAL_HOSTS = {"localhost", "localhost.localdomain", "ip6-localhost", "ip6-loopback"}


def _is_blocked_address(address: str) -> bool:
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return False
    return (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_reserved
        or ip.is_multicast
        or ip.is_unspecified
    )


def _resolves_to_blocked(host: str) -> bool:
    try:
        infos = socket.getaddrinfo(host, None)
    except OSError:
        # DNS не ответил: запрос к такому адресу тоже не пройдёт, сохранение не блокируем.
        return False
    return any(_is_blocked_address(str(info[4][0])) for info in infos)


def validate_llm_url(url: str, *, allow_private: bool = False) -> str:
    """Только http/https; приватные и локальные адреса запрещены без allow_private."""
    value = url.strip()
    parts = urlsplit(value)
    if parts.scheme not in {"http", "https"}:
        raise ValidationFailedError("URL LLM должен начинаться с http:// или https://")
    host = parts.hostname
    if not host:
        raise ValidationFailedError("URL LLM должен содержать хост")
    if allow_private:
        return value
    hostname = host.lower().rstrip(".")
    if hostname in _LOCAL_HOSTS or hostname.endswith(".localhost") or hostname.endswith(".local"):
        raise ValidationFailedError("Локальные адреса запрещены в URL LLM")
    if _is_blocked_address(hostname) or _resolves_to_blocked(hostname):
        raise ValidationFailedError("Приватные и локальные адреса запрещены в URL LLM")
    return value
