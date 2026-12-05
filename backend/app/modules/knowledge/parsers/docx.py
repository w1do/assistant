"""Парсер DOCX (python-docx)."""

from pathlib import Path

from docx import Document as DocxDocument
from docx.opc.exceptions import PackageNotFoundError

from app.modules.knowledge.parsers.base import ParsedPage, ParserError


def parse_docx(path: Path) -> list[ParsedPage]:
    try:
        document = DocxDocument(str(path))
    except (PackageNotFoundError, ValueError, KeyError, OSError) as exc:
        raise ParserError("DOCX повреждён или имеет неверный формат") from exc
    parts: list[str] = [paragraph.text for paragraph in document.paragraphs]
    for table in document.tables:
        for row in table.rows:
            cells = [cell.text.strip() for cell in row.cells if cell.text.strip()]
            if cells:
                parts.append(" | ".join(cells))
    text = "\n".join(part for part in parts if part.strip()).strip()
    if not text:
        raise ParserError("В документе не найден текст")
    return [ParsedPage(page=1, text=text)]
