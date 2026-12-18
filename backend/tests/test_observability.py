"""Наблюдаемость: форматы логов, trace_id, проверки liveness/readiness."""

import io
import json
import logging
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timedelta

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.logging import configure_logging, trace_id_var


@contextmanager
def _capture_logging(stream: io.StringIO) -> Iterator[None]:
    """Добавляет потоковый обработчик и возвращает логирование к исходному состоянию."""
    root = logging.getLogger()
    names = ("", "uvicorn", "uvicorn.error", "uvicorn.access")
    saved = [
        (
            logging.getLogger(name),
            logging.getLogger(name).level,
            [
                (handler, handler.formatter, list(handler.filters))
                for handler in logging.getLogger(name).handlers
            ],
        )
        for name in names
    ]
    handler = logging.StreamHandler(stream)
    root.addHandler(handler)
    try:
        yield
    finally:
        root.removeHandler(handler)
        for logger, level, handlers_state in saved:
            logger.setLevel(level)
            for saved_handler, formatter, filters in handlers_state:
                saved_handler.setFormatter(formatter)
                saved_handler.filters = filters


def test_json_logging_has_fields_trace_id_and_redacts_secret() -> None:
    stream = io.StringIO()
    token = trace_id_var.set("json-trace")
    try:
        with _capture_logging(stream):
            configure_logging(logging.INFO, "json")
            logger = logging.getLogger("tests.observability.json")
            logger.info(
                "Запрос https://api.telegram.org/bot%s/getMe",
                "123456:ABCsecretToken",
            )
    finally:
        trace_id_var.reset(token)

    lines = [line for line in stream.getvalue().splitlines() if line.strip()]
    assert len(lines) == 1
    payload = json.loads(lines[0])
    assert payload["level"] == "INFO"
    assert payload["logger"] == "tests.observability.json"
    assert payload["trace_id"] == "json-trace"
    assert "bot***" in payload["message"]
    assert "123456:ABCsecretToken" not in lines[0]
    ts = datetime.fromisoformat(payload["ts"])
    assert ts.utcoffset() == timedelta(0)


def test_json_logging_writes_exception_as_string() -> None:
    stream = io.StringIO()
    with _capture_logging(stream):
        configure_logging(logging.INFO, "json")
        logger = logging.getLogger("tests.observability.exc")
        try:
            raise RuntimeError("https://api.telegram.org/bot123456:ABCsecret/getMe")
        except RuntimeError:
            logger.exception("Сбой запроса")

    payload = json.loads(stream.getvalue().strip())
    assert isinstance(payload["exc_info"], str)
    assert "RuntimeError" in payload["exc_info"]
    assert "ABCsecret" not in payload["exc_info"]


def test_text_logging_includes_trace_id_when_present() -> None:
    stream = io.StringIO()
    token = trace_id_var.set("text-trace")
    try:
        with _capture_logging(stream):
            configure_logging(logging.INFO, "text")
            logger = logging.getLogger("tests.observability.text")
            logger.info("Текстовое сообщение")
            trace_id_var.set(None)
            logger.info("Без trace_id")
    finally:
        trace_id_var.reset(token)

    output = stream.getvalue()
    assert "trace_id=text-trace Текстовое сообщение" in output
    assert "trace_id=None" not in output


@pytest.mark.parametrize("value", ["", "verbose", "INFOO"])
def test_settings_reject_invalid_log_level(monkeypatch, value: str) -> None:
    monkeypatch.setenv("LOG_LEVEL", value)
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_settings_normalize_log_level_and_accept_json_format(monkeypatch) -> None:
    monkeypatch.setenv("LOG_LEVEL", "debug")
    monkeypatch.setenv("LOG_FORMAT", "json")
    settings = Settings(_env_file=None)
    assert settings.log_level == "DEBUG"
    assert settings.log_format == "json"


def test_settings_reject_invalid_log_format(monkeypatch) -> None:
    monkeypatch.setenv("LOG_FORMAT", "xml")
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


async def test_live_returns_ok(client: AsyncClient) -> None:
    response = await client.get("/api/v1/live")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


async def test_ready_returns_ok_in_test_client(client: AsyncClient) -> None:
    response = await client.get("/api/v1/ready")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["db"] == "ok"
    assert body["redis"] in {"ok", "skipped"}


async def test_ready_returns_503_when_db_fails(client: AsyncClient, monkeypatch) -> None:
    async def fail_execute(self, *args, **kwargs):
        raise RuntimeError("database unavailable")

    monkeypatch.setattr(AsyncSession, "execute", fail_execute)
    response = await client.get("/api/v1/ready")
    assert response.status_code == 503
    assert response.json() == {"status": "degraded", "db": "error", "redis": "skipped"}


async def test_ready_returns_503_when_redis_fails(client: AsyncClient, app: FastAPI) -> None:
    class FailingRedis:
        async def ping(self) -> bool:
            raise RuntimeError("redis unavailable")

    app.state.redis_client = FailingRedis()
    response = await client.get("/api/v1/ready")
    assert response.status_code == 503
    assert response.json() == {"status": "degraded", "db": "ok", "redis": "error"}


async def test_trace_id_var_reset_after_request(app: FastAPI) -> None:
    observed: list[str | None] = []

    async def probe() -> dict[str, bool]:
        observed.append(trace_id_var.get())
        return {"ok": True}

    app.add_api_route("/__test__/trace-probe", probe)
    assert trace_id_var.get() is None
    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
    ) as probe_client:
        response = await probe_client.get("/__test__/trace-probe")

    assert response.status_code == 200
    trace_id = response.headers["X-Request-ID"]
    assert observed == [trace_id]
    assert trace_id_var.get() is None
