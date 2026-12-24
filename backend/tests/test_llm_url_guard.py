"""SSRF-валидация LLM-URL: схемы, локальные и приватные адреса, DNS best-effort."""

import socket

import pytest

from app.core.errors import ValidationFailedError
from app.shared.llm.url_guard import validate_llm_url


def _addrinfo(ip: str):
    return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, 443))]


@pytest.fixture(autouse=True)
def public_dns(monkeypatch) -> None:
    """По умолчанию любой хост резолвится в публичный адрес."""
    monkeypatch.setattr(socket, "getaddrinfo", lambda host, port: _addrinfo("93.184.216.34"))


def test_public_https_url_passes() -> None:
    assert validate_llm_url("https://llm.example.com/v1") == "https://llm.example.com/v1"


def test_http_url_passes_and_strips_whitespace() -> None:
    assert validate_llm_url("  http://llm.example.com  ") == "http://llm.example.com"


@pytest.mark.parametrize("url", ["ftp://llm.example.com", "file:///etc/passwd", "gopher://x"])
def test_non_http_schemes_rejected(url: str) -> None:
    with pytest.raises(ValidationFailedError):
        validate_llm_url(url)


def test_missing_host_rejected() -> None:
    with pytest.raises(ValidationFailedError):
        validate_llm_url("https:///v1")


@pytest.mark.parametrize(
    "url",
    [
        "http://localhost:11434",
        "http://localhost./v1",
        "http://foo.localhost/v1",
        "http://printer.local/v1",
    ],
)
def test_local_hostnames_rejected(url: str) -> None:
    with pytest.raises(ValidationFailedError):
        validate_llm_url(url)


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1/v1",
        "http://127.8.9.10/v1",
        "http://[::1]/v1",
        "http://10.0.0.5/v1",
        "http://192.168.1.1/v1",
        "http://172.16.0.1/v1",
        "http://169.254.169.254/v1",
        "http://0.0.0.0/v1",
    ],
)
def test_private_ip_literals_rejected(url: str) -> None:
    with pytest.raises(ValidationFailedError):
        validate_llm_url(url)


def test_hostname_resolving_to_private_rejected(monkeypatch) -> None:
    monkeypatch.setattr(socket, "getaddrinfo", lambda host, port: _addrinfo("127.0.0.1"))
    with pytest.raises(ValidationFailedError):
        validate_llm_url("https://sneaky.example.com/v1")


def test_dns_failure_does_not_block(monkeypatch) -> None:
    def failing(host, port):
        raise socket.gaierror("no dns")

    monkeypatch.setattr(socket, "getaddrinfo", failing)
    assert validate_llm_url("https://unknown.example.com/v1") == "https://unknown.example.com/v1"


def test_allow_private_permits_localhost() -> None:
    assert (
        validate_llm_url("http://localhost:11434", allow_private=True) == "http://localhost:11434"
    )
    assert validate_llm_url("http://127.0.0.1/v1", allow_private=True) == "http://127.0.0.1/v1"
