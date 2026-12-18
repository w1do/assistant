"""Единый конверт ошибок API."""

from typing import Any
from uuid import uuid4

from pydantic import BaseModel


class ErrorDetail(BaseModel):
    code: str
    message: str
    details: Any | None = None


class ErrorResponse(BaseModel):
    error: ErrorDetail
    trace_id: str


def error_payload(
    code: str,
    message: str,
    details: Any | None = None,
    *,
    trace_id: str | None = None,
) -> dict[str, Any]:
    """Тело ошибки в формате `{"error": {"code", "message", "details"}, "trace_id"}`."""
    return {
        "error": {"code": code, "message": message, "details": details},
        "trace_id": trace_id or uuid4().hex,
    }
