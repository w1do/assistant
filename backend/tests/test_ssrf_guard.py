"""SSRF-guard адресов внешнего сервиса."""

import asyncio
import socket
from collections.abc import AsyncIterator

import pytest
import pytest_asyncio

from app.shared.ssrf import (
    BLOCKED_ADDRESS_MESSAGE,
    DNS_FAILURE_MESSAGE,
    HTTPS_REQUIRED_MESSAGE,
    INVALID_URL_MESSAGE,
    USERINFO_FORBIDDEN_MESSAGE,
    ExternalUrlBlockedError,
    validate_external_url,
)

PUBLIC_IPV4 = "93.184.216.34"
PUBLIC_IPV6 = "2606:4700:4700::1111"


class DnsMock:
    """Управляемый резолвер вместо loop.getaddrinfo."""

    def __init__(self) -> None:
        self.answers: dict[str, list[str] | Exception] = {}
        self.calls: list[tuple[str, int]] = []

    async def getaddrinfo(
        self,
        host: str,
        port: int,
        *,
        family: int = 0,
        type: int = 0,
        proto: int = 0,
        flags: int = 0,
    ) -> list[tuple]:
        self.calls.append((host, port))
        answer = self.answers.get(host)
        if answer is None:
            raise socket.gaierror(socket.EAI_NONAME, "Name or service not known")
        if isinstance(answer, Exception):
            raise answer
        infos = []
        for address in answer:
            ipv6 = ":" in address
            family_value = socket.AF_INET6 if ipv6 else socket.AF_INET
            sockaddr: tuple = (address, port, 0, 0) if ipv6 else (address, port)
            infos.append((family_value, socket.SOCK_STREAM, 6, "", sockaddr))
        return infos


@pytest_asyncio.fixture
async def dns(monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[DnsMock]:
    mock = DnsMock()
    loop = asyncio.get_running_loop()
    monkeypatch.setattr(loop, "getaddrinfo", mock.getaddrinfo)
    yield mock


@pytest.mark.parametrize(
    ("url", "message"),
    [
        (None, INVALID_URL_MESSAGE),
        ("", INVALID_URL_MESSAGE),
        ("   ", INVALID_URL_MESSAGE),
        ("not-a-url", INVALID_URL_MESSAGE),
        ("//example.com/api", INVALID_URL_MESSAGE),
        ("http://example.com/api", HTTPS_REQUIRED_MESSAGE),
        ("ftp://example.com/api", HTTPS_REQUIRED_MESSAGE),
        ("https://", INVALID_URL_MESSAGE),
        ("https:///api", INVALID_URL_MESSAGE),
        ("https://exa mple.com/api", INVALID_URL_MESSAGE),
        ("https://example.com:99999/api", INVALID_URL_MESSAGE),
        ("https://example.com:abc/api", INVALID_URL_MESSAGE),
        ("https://example.com\\@127.0.0.1/api", INVALID_URL_MESSAGE),
        ("https://[::1/api", INVALID_URL_MESSAGE),
        ("https://user:pass@example.com/api", USERINFO_FORBIDDEN_MESSAGE),
        ("https://user@example.com/api", USERINFO_FORBIDDEN_MESSAGE),
        ("https://@example.com/api", USERINFO_FORBIDDEN_MESSAGE),
    ],
)
async def test_rejects_invalid_urls(url: str | None, message: str, dns: DnsMock) -> None:
    with pytest.raises(ExternalUrlBlockedError) as exc_info:
        await validate_external_url(url)
    assert str(exc_info.value) == message
    assert dns.calls == []


@pytest.mark.parametrize(
    "url",
    [
        "https://10.0.0.1/api",
        "https://172.16.0.1/api",
        "https://192.168.1.10/api",
        "https://127.0.0.1/api",
        "https://169.254.169.254/latest/meta-data",
        "https://0.0.0.0/api",
        "https://224.0.0.1/api",
        "https://240.0.0.1/api",
        "https://[::1]/api",
        "https://[fe80::1]/api",
        "https://[fc00::1]/api",
        "https://[ff02::1]/api",
        "https://[::]/api",
        "https://[::ffff:127.0.0.1]/api",
        "https://[::ffff:10.0.0.1]/api",
    ],
)
async def test_rejects_non_global_ip_literals(url: str, dns: DnsMock) -> None:
    with pytest.raises(ExternalUrlBlockedError) as exc_info:
        await validate_external_url(url)
    assert str(exc_info.value) == BLOCKED_ADDRESS_MESSAGE
    assert dns.calls == []


@pytest.mark.parametrize(
    "url",
    [
        f"https://{PUBLIC_IPV4}/api/v1",
        f"https://[{PUBLIC_IPV6}]/api/v1",
        f"https://[::ffff:{PUBLIC_IPV4}]/api/v1",
    ],
)
async def test_allows_public_ip_literals(url: str, dns: DnsMock) -> None:
    assert await validate_external_url(url) == url
    assert dns.calls == []


@pytest.mark.parametrize(
    "addresses",
    [
        ["127.0.0.1"],
        ["::1"],
        ["::ffff:127.0.0.1"],
        ["fe80::1"],
        ["224.0.0.1"],
        [PUBLIC_IPV4, "10.0.0.5"],
        [PUBLIC_IPV6, "169.254.169.254"],
    ],
)
async def test_rejects_hostname_when_any_resolved_address_is_non_global(
    addresses: list[str],
    dns: DnsMock,
) -> None:
    dns.answers["rebind.test"] = addresses
    with pytest.raises(ExternalUrlBlockedError) as exc_info:
        await validate_external_url("https://rebind.test:8443/api")
    assert str(exc_info.value) == BLOCKED_ADDRESS_MESSAGE
    assert dns.calls == [("rebind.test", 8443)]


@pytest.mark.parametrize(
    "answer",
    [
        socket.gaierror(socket.EAI_NONAME, "Name or service not known"),
        OSError("network down"),
        UnicodeError("idna"),
    ],
)
async def test_rejects_hostname_on_dns_failure(
    answer: Exception,
    dns: DnsMock,
) -> None:
    dns.answers["down.test"] = answer
    with pytest.raises(ExternalUrlBlockedError) as exc_info:
        await validate_external_url("https://down.test/api")
    message = str(exc_info.value)
    assert message == DNS_FAILURE_MESSAGE
    assert "down.test" not in message
    assert "Name or service" not in message


async def test_rejects_hostname_without_resolved_addresses(dns: DnsMock) -> None:
    dns.answers["empty.test"] = []
    with pytest.raises(ExternalUrlBlockedError) as exc_info:
        await validate_external_url("https://empty.test/api")
    assert str(exc_info.value) == DNS_FAILURE_MESSAGE
    assert dns.calls == [("empty.test", 443)]


async def test_allows_public_hostname_and_preserves_path(dns: DnsMock) -> None:
    dns.answers["rag.example.com"] = [PUBLIC_IPV4, PUBLIC_IPV6]
    url = "  https://rag.example.com:8443/api/v1/  "
    assert await validate_external_url(url) == "https://rag.example.com:8443/api/v1/"
    assert dns.calls == [("rag.example.com", 8443)]


async def test_uses_default_https_port_for_resolution(dns: DnsMock) -> None:
    dns.answers["rag.example.com"] = [PUBLIC_IPV4]
    assert (
        await validate_external_url("https://rag.example.com/api") == "https://rag.example.com/api"
    )
    assert dns.calls == [("rag.example.com", 443)]


async def test_allowlist_allows_private_host_without_dns(dns: DnsMock) -> None:
    dns.answers["rag.local"] = ["127.0.0.1"]
    url = "https://Rag.Local:8443/api/v1"
    assert await validate_external_url(url, allowed_hosts=[" RAG.LOCAL "]) == url
    assert dns.calls == []


async def test_allowlist_allows_dns_restriction(dns: DnsMock) -> None:
    assert (
        await validate_external_url("https://rag.local/api", allowed_hosts=["rag.local"])
        == "https://rag.local/api"
    )
    assert dns.calls == []


async def test_allowlist_allows_private_ip_literal(dns: DnsMock) -> None:
    url = "https://10.0.0.5/api"
    assert await validate_external_url(url, allowed_hosts=["10.0.0.5"]) == url
    assert dns.calls == []


@pytest.mark.parametrize("url", ["http://rag.local/api", "ftp://rag.local/api"])
async def test_allowlist_keeps_https_requirement(url: str, dns: DnsMock) -> None:
    with pytest.raises(ExternalUrlBlockedError) as exc_info:
        await validate_external_url(url, allowed_hosts=["rag.local"])
    assert str(exc_info.value) == HTTPS_REQUIRED_MESSAGE
    assert dns.calls == []


async def test_allowlist_keeps_userinfo_requirement(dns: DnsMock) -> None:
    with pytest.raises(ExternalUrlBlockedError) as exc_info:
        await validate_external_url(
            "https://user:pass@rag.local/api",
            allowed_hosts=["rag.local"],
        )
    assert str(exc_info.value) == USERINFO_FORBIDDEN_MESSAGE
    assert dns.calls == []


async def test_allowlist_matches_exact_hostname(dns: DnsMock) -> None:
    dns.answers["evil.rag.local"] = ["127.0.0.1"]
    with pytest.raises(ExternalUrlBlockedError) as exc_info:
        await validate_external_url("https://evil.rag.local/api", allowed_hosts=["rag.local"])
    assert str(exc_info.value) == BLOCKED_ADDRESS_MESSAGE
    assert dns.calls == [("evil.rag.local", 443)]
