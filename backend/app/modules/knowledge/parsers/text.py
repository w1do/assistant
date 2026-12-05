"""Парсер простого текста, Markdown и CSV."""

from pathlib import Path

from app.modules.knowledge.parsers.base import ParsedPage, ParserError

ENCODINGS = ("utf-8", "cp1251")


def read_text(path: Path) -> str:
    raw = path.read_bytes()
    for encoding in ENCODINGS:
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise ParserError("Не удалось определить кодировку файла (нужен UTF-8)")


def parse_text(path: Path) -> list[ParsedPage]:
    text = read_text(path).strip()
    if not text:
        raise ParserError("Файл не содержит текста")
    return [ParsedPage(page=1, text=text)]
