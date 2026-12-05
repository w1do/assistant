"""Реестр парсеров по расширению."""

from pathlib import Path

from app.modules.knowledge.parsers.base import ParsedPage, ParserError
from app.modules.knowledge.parsers.docx import parse_docx
from app.modules.knowledge.parsers.html import parse_html
from app.modules.knowledge.parsers.pdf import parse_pdf
from app.modules.knowledge.parsers.text import parse_text

PARSERS = {
    "pdf": parse_pdf,
    "docx": parse_docx,
    "txt": parse_text,
    "md": parse_text,
    "csv": parse_text,
    "html": parse_html,
}


def parse_document(path: Path, extension: str) -> list[ParsedPage]:
    parser = PARSERS.get(extension)
    if parser is None:
        raise ParserError(f"Формат .{extension} не поддерживается")
    return parser(path)


__all__ = ["PARSERS", "ParsedPage", "ParserError", "parse_document"]
