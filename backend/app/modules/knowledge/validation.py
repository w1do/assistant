"""Валидация документов: расширение, сигнатура, читаемость парсером."""

from pathlib import Path

from app.core.errors import FileCorruptedError, UnsupportedFileError
from app.modules.knowledge.parsers import ParserError, parse_document
from app.modules.knowledge.parsers.text import read_text

ALLOWED_EXTENSIONS = ("pdf", "docx", "txt", "md", "csv", "html")
MAX_DOCUMENTS_PER_ASSISTANT = 20

_MAGIC = {
    "pdf": (b"%PDF-",),
    "docx": (b"PK\x03\x04",),
}
SUPPORTED_HINT = ", ".join(f".{extension}" for extension in ALLOWED_EXTENSIONS)


def normalize_extension(filename: str) -> str:
    suffix = Path(filename or "").suffix.lower().lstrip(".")
    if suffix not in ALLOWED_EXTENSIONS:
        raise UnsupportedFileError(
            f"Формат не поддерживается. Допустимые форматы: {SUPPORTED_HINT}"
        )
    return suffix


def validate_signature(extension: str, data: bytes) -> None:
    """Проверяет сигнатуру файла и отсутствие бинарного мусора в текстовых форматах."""
    if extension in _MAGIC:
        if not any(data.startswith(signature) for signature in _MAGIC[extension]):
            raise FileCorruptedError(f"Файл .{extension} повреждён: неверная сигнатура")
        return
    if b"\x00" in data:
        raise FileCorruptedError(f"Файл .{extension} повреждён: содержит бинарные данные")


def ensure_parseable(path: Path, extension: str) -> None:
    """Разбор на этапе загрузки: битый/зашифрованный файл отклоняется сразу."""
    try:
        parse_document(path, extension)
    except ParserError as exc:
        raise FileCorruptedError(str(exc)) from exc


def read_text_checked(data: bytes) -> str:
    """Текстовая проверка для txt/md/csv: кодировка должна читаться."""
    try:
        for encoding in ("utf-8", "cp1251"):
            try:
                return data.decode(encoding)
            except UnicodeDecodeError:
                continue
    except ValueError as exc:
        raise FileCorruptedError("Файл повреждён") from exc
    raise FileCorruptedError("Не удалось определить кодировку файла (нужен UTF-8)")


__all__ = [
    "ALLOWED_EXTENSIONS",
    "MAX_DOCUMENTS_PER_ASSISTANT",
    "ensure_parseable",
    "normalize_extension",
    "read_text",
    "read_text_checked",
    "validate_signature",
]
