"""Настройка логирования с вырезанием секретов."""

import logging
import re

LOG_FORMAT = "%(asctime)s %(levelname)-8s %(name)s: %(message)s"

_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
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
        return True


def configure_logging(level: int = logging.INFO) -> None:
    logging.basicConfig(level=level, format=LOG_FORMAT)
    redaction = SecretRedactionFilter()
    root = logging.getLogger()
    for handler in root.handlers:
        handler.addFilter(redaction)
    logging.getLogger("sqlalchemy.engine").setLevel(logging.WARNING)
