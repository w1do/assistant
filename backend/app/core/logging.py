"""Настройка логирования с вырезанием секретов."""

import json
import logging
import re
import traceback
from contextvars import ContextVar
from datetime import UTC, datetime
from typing import Any, Literal

LOG_FORMAT = "%(asctime)s %(levelname)-8s %(name)s: %(message)s"
trace_id_var: ContextVar[str | None] = ContextVar("trace_id", default=None)

_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"(?i)\bbot\d+:[A-Za-z0-9_-]+"), "bot***"),
    (re.compile(r"\b\d{5,}:[A-Za-z0-9_-]{6,}\b"), "***"),
    (re.compile(r"(?i)(bearer\s+)[A-Za-z0-9._\-]+"), r"\1***"),
    (re.compile(r"\bsk-[A-Za-z0-9_\-]{6,}\b"), "sk-…***"),
    (
        re.compile(
            r"(?i)((?:password|passwd|secret|token|api[_\-]?key|authorization)\s*[=:]\s*)\S+"
        ),
        r"\1***",
    ),
)


def redact_secrets(message: str) -> str:
    """Убирает из строки лога токены, ключи и пароли."""
    result = message
    for pattern, replacement in _PATTERNS:
        result = pattern.sub(replacement, result)
    return result


class SecretRedactionFilter(logging.Filter):
    """Фильтр, который переписывает сообщение перед форматированием."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.msg = redact_secrets(record.getMessage())
        record.args = ()
        if record.exc_info:
            record.exc_text = redact_secrets("".join(traceback.format_exception(*record.exc_info)))
        if record.stack_info:
            record.stack_info = redact_secrets(record.stack_info)
        return True


class TraceIdFilter(logging.Filter):
    """Кладёт trace_id текущего запроса из contextvars в запись лога."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.trace_id = trace_id_var.get()
        return True


class TextFormatter(logging.Formatter):
    """Текстовый формат LOG_FORMAT; trace_id добавляется при наличии."""

    def __init__(self) -> None:
        super().__init__(LOG_FORMAT)
        self._plain = logging.Formatter(LOG_FORMAT)
        self._with_trace = logging.Formatter(
            LOG_FORMAT.replace("%(message)s", "trace_id=%(trace_id)s %(message)s")
        )

    def format(self, record: logging.LogRecord) -> str:
        formatter = self._with_trace if getattr(record, "trace_id", None) else self._plain
        return formatter.format(record)


class JsonFormatter(logging.Formatter):
    """Однострочный JSON-лог для сборщиков и структурированного поиска."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "ts": datetime.fromtimestamp(record.created, tz=UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        trace_id = getattr(record, "trace_id", None)
        if trace_id:
            payload["trace_id"] = trace_id
        if record.exc_info:
            payload["exc_info"] = record.exc_text or self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False)


def configure_logging(
    level: int = logging.INFO, log_format: Literal["text", "json"] = "text"
) -> None:
    """Настраивает уровень, формат логов и фильтры маскировки секретов/trace_id."""
    logging.basicConfig(level=level, format=LOG_FORMAT)
    logging.getLogger().setLevel(level)
    formatter: logging.Formatter = JsonFormatter() if log_format == "json" else TextFormatter()
    redaction = SecretRedactionFilter()
    trace = TraceIdFilter()
    for name in ("", "uvicorn", "uvicorn.error", "uvicorn.access"):
        for handler in logging.getLogger(name).handlers:
            if not any(isinstance(item, SecretRedactionFilter) for item in handler.filters):
                handler.addFilter(redaction)
            if not any(isinstance(item, TraceIdFilter) for item in handler.filters):
                handler.addFilter(trace)
            handler.setFormatter(formatter)
    logging.getLogger("sqlalchemy.engine").setLevel(logging.WARNING)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)
