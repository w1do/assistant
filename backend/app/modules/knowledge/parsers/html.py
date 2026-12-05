"""Парсер HTML: извлекает текст без разметки."""

from html import unescape
from html.parser import HTMLParser
from pathlib import Path

from app.modules.knowledge.parsers.base import ParsedPage, ParserError
from app.modules.knowledge.parsers.text import read_text

SKIP_TAGS = {"script", "style"}


class _TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self._parts: list[str] = []
        self._skip_depth = 0

    def handle_starttag(self, tag: str, attrs) -> None:
        if tag in SKIP_TAGS:
            self._skip_depth += 1
        if tag in {"p", "br", "div", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6"}:
            self._parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in SKIP_TAGS and self._skip_depth:
            self._skip_depth -= 1

    def handle_data(self, data: str) -> None:
        if not self._skip_depth:
            self._parts.append(data)

    def text(self) -> str:
        raw = "".join(self._parts)
        lines = [line.strip() for line in raw.splitlines()]
        return "\n".join(line for line in lines if line)


def parse_html(path: Path) -> list[ParsedPage]:
    extractor = _TextExtractor()
    try:
        extractor.feed(read_text(path))
    except Exception as exc:
        raise ParserError("HTML повреждён или имеет неверный формат") from exc
    text = unescape(extractor.text()).strip()
    if not text:
        raise ParserError("HTML не содержит текста")
    return [ParsedPage(page=1, text=text)]
