"""Базовые типы парсеров документов."""

from dataclasses import dataclass
from pathlib import Path
from typing import Protocol


@dataclass(frozen=True)
class ParsedPage:
    """Текст одной страницы (для DOCX/TXT/MD страница всегда первая)."""

    page: int
    text: str


class ParserError(Exception):
    """Внутренняя ошибка разбора: наружу превращается в file_corrupted."""


class PageParser(Protocol):
    def __call__(self, path: Path) -> list[ParsedPage]: ...
