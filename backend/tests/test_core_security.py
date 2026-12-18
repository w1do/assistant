"""Безопасность ядра: маскировка секретов, media, trace_id и заголовки ответов."""

import io
import logging
from pathlib import Path

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from pydantic import ValidationError

from app.core.config import Settings, get_settings
from app.core.logging import (
    SecretRedactionFilter,
    configure_logging,
    redact_secrets,
)
from app.main import create_app

TELEGRAM_URL = "https://api.telegram.org/bot123456:SECRET_TOKEN/getMe"


def test_redact_secrets_masks_telegram_token() -> None:
    redacted = redact_secrets(TELEGRAM_URL)
    assert "SECRET_TOKEN" not in redacted
    assert "123456:SECRET_TOKEN" not in redacted
    assert redacted == "https://api.telegram.org/bot***/getMe"

    raw = "123456:SECRET_TOKEN"
    assert "SECRET_TOKEN" not in redact_secrets(f"bot{raw}")
    assert "SECRET_TOKEN" not in redact_secrets(f"токен {raw}")


def test_secret_filter_redacts_log_message_and_exception_traceback() -> None:
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(logging.Formatter("%(message)s"))
    handler.addFilter(SecretRedactionFilter())
    logger = logging.getLogger("tests.secret-redaction")
    logger.setLevel(logging.INFO)
    logger.propagate = False
    logger.addHandler(handler)
    try:
        logger.info("GET https://api.telegram.org/bot%s/getMe", "123456:SECRET_TOKEN")
        try:
            raise RuntimeError(TELEGRAM_URL)
        except RuntimeError:
            logger.exception("Сбой запроса")
    finally:
        logger.removeHandler(handler)

    output = stream.getvalue()
    assert "SECRET_TOKEN" not in output
    assert "bot***" in output


def test_configure_logging_mutes_http_loggers_and_keeps_single_filter() -> None:
    httpx_logger = logging.getLogger("httpx")
    httpcore_logger = logging.getLogger("httpcore")
    previous_httpx_level = httpx_logger.level
    previous_httpcore_level = httpcore_logger.level
    root_handler = logging.StreamHandler(io.StringIO())
    root = logging.getLogger()
    root.addHandler(root_handler)
    uvicorn_logger = logging.getLogger("uvicorn.error")
    uvicorn_handler = logging.StreamHandler(io.StringIO())
    uvicorn_logger.addHandler(uvicorn_handler)
    try:
        configure_logging(logging.INFO)
        configure_logging(logging.INFO)

        assert httpx_logger.level == logging.WARNING
        assert httpcore_logger.level == logging.WARNING
        for handler in (root_handler, uvicorn_handler):
            filters = [item for item in handler.filters if isinstance(item, SecretRedactionFilter)]
            assert len(filters) == 1
    finally:
        root.removeHandler(root_handler)
        uvicorn_logger.removeHandler(uvicorn_handler)
        httpx_logger.setLevel(previous_httpx_level)
        httpcore_logger.setLevel(previous_httpcore_level)


def test_settings_parse_allowed_hosts_and_trusted_proxies(monkeypatch) -> None:
    monkeypatch.setenv("EXTERNAL_KB_ALLOWED_HOSTS", " Example.COM, , rag.local ")
    monkeypatch.setenv("TRUSTED_PROXY_NETWORKS", "10.0.0.0/8, 2001:db8::/32")

    settings = Settings(_env_file=None)

    assert settings.external_kb_allowed_hosts == ["example.com", "rag.local"]
    assert settings.trusted_proxy_networks == ["10.0.0.0/8", "2001:db8::/32"]


def test_settings_reject_invalid_trusted_proxy_network(monkeypatch) -> None:
    monkeypatch.setenv("TRUSTED_PROXY_NETWORKS", "10.0.0.0/8, not-a-cidr")

    with pytest.raises(ValidationError):
        Settings(_env_file=None)


async def test_media_serves_only_avatars(client: AsyncClient, media_root: Path) -> None:
    document = media_root / "documents" / "workspace" / "doc.pdf"
    document.parent.mkdir(parents=True, exist_ok=True)
    document.write_bytes(b"%PDF-1.4 secret")
    avatar = media_root / "avatars" / "assistant" / "avatar.png"
    avatar.parent.mkdir(parents=True, exist_ok=True)
    avatar.write_bytes(b"\x89PNG\r\n\x1a\navatar")

    denied = await client.get("/media/documents/workspace/doc.pdf")
    assert denied.status_code == 404

    served = await client.get("/media/avatars/assistant/avatar.png")
    assert served.status_code == 200
    assert served.content == avatar.read_bytes()


async def test_error_envelopes_have_trace_id_matching_response_header(
    client: AsyncClient,
) -> None:
    responses = [
        (await client.get("/api/v1/workspaces"), 401, "unauthenticated"),
        (await client.get("/api/v1/does-not-exist"), 404, "not_found"),
        (
            await client.post(
                "/api/v1/auth/register",
                json={"email": "not-an-email", "password": "short", "full_name": ""},
            ),
            422,
            "validation_failed",
        ),
    ]

    for response, status_code, code in responses:
        assert response.status_code == status_code, response.text
        body = response.json()
        assert body["error"]["code"] == code
        assert set(body["error"]) == {"code", "message", "details"}
        trace_id = body["trace_id"]
        assert isinstance(trace_id, str) and len(trace_id) == 32
        assert response.headers["X-Request-ID"] == trace_id
        assert response.headers["X-Content-Type-Options"] == "nosniff"


async def test_unhandled_error_returns_trace_without_exception_text(app: FastAPI) -> None:
    async def boom() -> None:
        raise RuntimeError("SECRET_INTERNAL_DETAIL")

    app.add_api_route("/__test__/boom", boom)
    async with AsyncClient(
        transport=ASGITransport(app=app, raise_app_exceptions=False),
        base_url="http://test",
    ) as raw_client:
        response = await raw_client.get("/__test__/boom")

    assert response.status_code == 500
    body = response.json()
    assert body["error"]["code"] == "internal_error"
    assert body["error"]["message"] == "Внутренняя ошибка сервера"
    assert "SECRET_INTERNAL_DETAIL" not in response.text
    assert isinstance(body["trace_id"], str) and len(body["trace_id"]) == 32
    assert response.headers["X-Request-ID"] == body["trace_id"]
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert "Content-Security-Policy-Report-Only" in response.headers
    assert "Content-Security-Policy" not in response.headers


async def test_security_headers_present_on_success_and_error(client: AsyncClient) -> None:
    success = await client.get("/api/v1/health")
    assert success.status_code == 200
    error = await client.get("/api/v1/does-not-exist")
    assert error.status_code == 404
    preflight = await client.options(
        "/api/v1/health",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert preflight.status_code == 200

    for response in (success, error, preflight):
        assert response.headers["X-Content-Type-Options"] == "nosniff"
        assert response.headers["X-Frame-Options"] == "DENY"
        assert response.headers["Referrer-Policy"] == "no-referrer"
        assert "camera=()" in response.headers["Permissions-Policy"]
        policy = response.headers["Content-Security-Policy-Report-Only"]
        assert "default-src 'self'" in policy
        assert "frame-ancestors 'none'" in policy
        assert "Content-Security-Policy" not in response.headers


async def test_hsts_header_in_production(monkeypatch) -> None:
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("SECRET_KEY", "test-production-secret-key")
    monkeypatch.setenv("ENCRYPTION_KEY", "test-production-encryption-key")
    get_settings.cache_clear()
    try:
        production_app = create_app()
        async with AsyncClient(
            transport=ASGITransport(app=production_app),
            base_url="http://test",
        ) as production_client:
            response = await production_client.get("/api/v1/does-not-exist")
    finally:
        get_settings.cache_clear()

    assert response.status_code == 404
    assert response.headers["Strict-Transport-Security"].startswith("max-age=")


async def test_hsts_header_on_https_request(app: FastAPI) -> None:
    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="https://test",
    ) as https_client:
        response = await https_client.get("/api/v1/does-not-exist")

    assert response.status_code == 404
    assert response.headers["Strict-Transport-Security"].startswith("max-age=")
