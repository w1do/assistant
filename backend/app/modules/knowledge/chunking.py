"""Чанкинг: окна ~800 токенов с перекрытием, границы по абзацам/предложениям."""

from collections.abc import Iterator, Sequence
from dataclasses import dataclass

from app.modules.knowledge.parsers.base import ParsedPage

CHUNK_MAX_CHARS = 3000  # ≈800 токенов при оценке 4 символа на токен
CHUNK_OVERLAP_RATIO = 0.15


@dataclass(frozen=True)
class Chunk:
    text: str
    page: int
    index: int


def _find_cut(text: str, start: int, end: int, max_chars: int) -> int | None:
    lower_bound = start + max_chars // 2
    for marker in ("\n\n", "\n", ". ", " "):
        position = text.rfind(marker, lower_bound, end)
        if position != -1:
            return position + len(marker)
    return None


def _windows(text: str, max_chars: int, overlap_chars: int) -> Iterator[str]:
    text = text.strip()
    length = len(text)
    start = 0
    while start < length:
        end = min(length, start + max_chars)
        if end < length:
            cut = _find_cut(text, start, end, max_chars)
            if cut is not None and cut > start:
                end = cut
        piece = text[start:end].strip()
        if piece:
            yield piece
        if end >= length:
            break
        start = max(end - overlap_chars, start + 1)


def chunk_pages(
    pages: Sequence[ParsedPage],
    *,
    max_chars: int = CHUNK_MAX_CHARS,
    overlap_ratio: float = CHUNK_OVERLAP_RATIO,
) -> list[Chunk]:
    overlap_chars = int(max_chars * overlap_ratio)
    chunks: list[Chunk] = []
    for page in pages:
        for piece in _windows(page.text, max_chars, overlap_chars):
            chunks.append(Chunk(text=piece, page=page.page, index=len(chunks)))
    return chunks
