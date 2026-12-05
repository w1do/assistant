"""Единый конверт ошибок API."""

from typing import Any

from pydantic import BaseModel


class ErrorDetail(BaseModel):
    code: str
    message: str
    details: Any | None = None


class ErrorResponse(BaseModel):
    error: ErrorDetail


def error_payload(code: str, message: str, details: Any | None = None) -> dict[str, Any]:
    """Тело ошибки в формате `{"error": {"code", "message", "details"}}`."""
    return {"error": {"code": code, "message": message, "details": details}}
