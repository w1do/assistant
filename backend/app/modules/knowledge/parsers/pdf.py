"""Парсер PDF с номерами страниц (pypdf)."""

from pathlib import Path

from pypdf import PdfReader
from pypdf.errors import PdfReadError

from app.modules.knowledge.parsers.base import ParsedPage, ParserError


def parse_pdf(path: Path) -> list[ParsedPage]:
    try:
        reader = PdfReader(str(path))
    except (PdfReadError, ValueError, OSError) as exc:
        raise ParserError("PDF повреждён или имеет неверный формат") from exc
    if reader.is_encrypted:
        try:
            if not reader.decrypt(""):
                raise ParserError("PDF зашифрован паролем")
        except ParserError:
            raise
        except Exception as exc:
            raise ParserError("PDF зашифрован паролем") from exc
    pages: list[ParsedPage] = []
    try:
        for number, page in enumerate(reader.pages, start=1):
            text = (page.extract_text() or "").strip()
            pages.append(ParsedPage(page=number, text=text))
    except Exception as exc:
        raise ParserError("Не удалось извлечь текст из PDF") from exc
    if not any(page.text for page in pages):
        raise ParserError("В PDF не найден текст (возможно, это скан)")
    return pages
