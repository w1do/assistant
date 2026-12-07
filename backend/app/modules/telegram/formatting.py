"""Markdown из ответов LLM в HTML-подмножество Telegram Bot API и разбиение сообщений."""

from __future__ import annotations

import html
import re
from collections.abc import Iterator

TELEGRAM_MESSAGE_LIMIT = 4096

_FENCE_RE = re.compile(r"^\s*```\s*(?P<language>[^\s`]*)\s*$")
_LANGUAGE_RE = re.compile(r"^[A-Za-z0-9_+.-]+$")
_HEADING_RE = re.compile(r"^\s{0,3}#{1,6}\s+(?P<text>.+?)\s*#*\s*$")
_HR_RE = re.compile(r"^\s*(?:-{3,}|\*{3,}|_{3,})\s*$")
_LIST_RE = re.compile(r"^(?P<indent>[ \t]*)(?:[-*+]|\d+[.)])\s+(?P<text>.*)$")
_QUOTE_RE = re.compile(r"^\s*&gt;\s?(?P<text>.*)$")
_TABLE_ROW_RE = re.compile(r"^\s*\|.*\|\s*$")
_TABLE_SEPARATOR_RE = re.compile(r"^\s*\|?\s*:?-{2,}:?\s*(?:\|\s*:?-{2,}:?\s*)*\|?\s*$")

_INLINE_RE = re.compile(
    r"(?P<ticks>`+)(?P<code>.+?)(?P=ticks)"
    r"|\[(?P<link_text>[^\]\n]+)\]\((?P<link_url>[^)\s]+)\)"
    r"|\*\*(?P<bold>.+?)\*\*"
    r"|(?<![^\W\d_])__(?P<bold_underscore>.+?)__(?![^\W\d_])"
    r"|~~(?P<strike>.+?)~~"
    r"|(?<!\*)\*(?P<italic>[^\s*](?:[^*\n]*[^\s*])?)\*(?!\*)"
    r"|(?<![^\W\d_])_(?P<italic_underscore>[^\s_](?:[^_\n]*[^\s_])?)_(?![^\W\d_])"
)

_TAG_RE = re.compile(r"</?[a-zA-Z][a-zA-Z0-9]*(?:\s[^>]*)?>", re.DOTALL)
_LINK_RE = re.compile(r'<a href="(?P<url>[^"]*)">(?P<text>.*?)</a>', re.DOTALL)

_TAG_TOKEN_RE = re.compile(r"<[^>]*>")
_OPEN_TAG_RE = re.compile(r"<(?P<name>[a-zA-Z][a-zA-Z0-9]*)(?:\s[^>]*)?>")
_CLOSE_TAG_RE = re.compile(r"</(?P<name>[a-zA-Z][a-zA-Z0-9]*)>")
_PARTIAL_ENTITY_RE = re.compile(r"&[A-Za-z0-9#]*$")


def markdown_to_telegram_html(text: str) -> str:
    """Конвертирует markdown в HTML, который разбирает Telegram Bot API."""
    escaped = html.escape(text, quote=False)
    lines = escaped.split("\n")
    blocks: list[str] = []
    index = 0
    while index < len(lines):
        line = lines[index]
        fence = _FENCE_RE.match(line)
        if fence is not None:
            block, index = _code_block(lines, index, fence.group("language"))
            blocks.append(block)
            continue
        if _TABLE_ROW_RE.match(line):
            block, index = _table(lines, index)
            blocks.append(block)
            continue
        heading = _HEADING_RE.match(line)
        if heading is not None:
            blocks.append(f"<b>{_inline(heading.group('text'))}</b>")
            index += 1
            continue
        if _HR_RE.match(line):
            blocks.append("─────")
            index += 1
            continue
        quote = _QUOTE_RE.match(line)
        if quote is not None:
            block, index = _quote(lines, index)
            blocks.append(block)
            continue
        listing = _LIST_RE.match(line)
        if listing is not None:
            indent = listing.group("indent").replace("\t", "    ")
            blocks.append(f"{indent}• {_inline(listing.group('text'))}")
            index += 1
            continue
        blocks.append(_inline(line))
        index += 1
    return "\n".join(blocks)


def markdown_to_plain(text: str) -> str:
    """Тот же markdown без разметки — для повторной отправки без parse_mode."""
    return html_to_plain(markdown_to_telegram_html(text))


def html_to_plain(html_text: str) -> str:
    """Снимает HTML-разметку Telegram: остаётся текст, ссылка становится «текст (адрес)»."""
    expanded = _LINK_RE.sub(
        lambda match: f"{match.group('text')} ({match.group('url')})", html_text
    )
    return html.unescape(_TAG_RE.sub("", expanded))


def split_message_html(text: str, limit: int = TELEGRAM_MESSAGE_LIMIT) -> list[str]:
    """Режет готовый HTML на части не длиннее limit по границам строк, закрывая теги."""
    if limit <= 0:
        raise ValueError("limit должен быть больше нуля")
    if len(text) <= limit:
        return [text]

    chunks: list[str] = []
    buffer: list[str] = []
    buffer_len = 0
    prefix_len = 0
    open_tags: list[tuple[str, str]] = []

    def closing_len(tags: list[tuple[str, str]]) -> int:
        return sum(len(name) + 3 for name, _ in tags)

    def close_tags() -> str:
        return "".join(f"</{name}>" for name, _ in reversed(open_tags))

    def has_content() -> bool:
        return buffer_len > prefix_len

    def flush() -> None:
        nonlocal buffer, buffer_len, prefix_len
        chunks.append("".join(buffer) + close_tags())
        buffer = [opening for _, opening in open_tags]
        prefix_len = sum(len(opening) for opening in buffer)
        buffer_len = prefix_len

    def fits(length: int, tags: list[tuple[str, str]]) -> bool:
        return buffer_len + length + closing_len(tags) <= limit

    def push_tag(token: str) -> None:
        nonlocal buffer_len, open_tags
        tags = _apply_tags(open_tags, token)
        if not fits(len(token), tags) and has_content():
            flush()
            tags = _apply_tags(open_tags, token)
        buffer.append(token)
        buffer_len += len(token)
        open_tags = tags

    def push_text(piece: str) -> None:
        nonlocal buffer_len
        while piece:
            room = limit - buffer_len - closing_len(open_tags)
            if room <= 0:
                if has_content():
                    flush()
                    continue
                room = 1
            cut = _safe_cut(piece, room)
            buffer.append(piece[:cut])
            buffer_len += cut
            piece = piece[cut:]
            if piece:
                flush()

    lines = text.split("\n")
    for index, line in enumerate(lines):
        unit = line if index == 0 else f"\n{line}"
        tags = _apply_tags(open_tags, line)
        if not fits(len(unit), tags) and has_content():
            flush()
            unit = line
            tags = _apply_tags(open_tags, line)
        if fits(len(unit), tags):
            buffer.append(unit)
            buffer_len += len(unit)
            open_tags = tags
            continue
        for kind, value in _tokens(line):
            if kind == "tag":
                push_tag(value)
            else:
                push_text(value)

    flush()
    return chunks or [text]


def _inline(text: str) -> str:
    def replace(match: re.Match[str]) -> str:
        if match.group("code") is not None:
            return f"<code>{match.group('code')}</code>"
        if match.group("link_text") is not None:
            url = match.group("link_url").replace('"', "&quot;")
            return f'<a href="{url}">{_inline(match.group("link_text"))}</a>'
        if match.group("bold") is not None:
            return f"<b>{_inline(match.group('bold'))}</b>"
        if match.group("bold_underscore") is not None:
            return f"<b>{_inline(match.group('bold_underscore'))}</b>"
        if match.group("strike") is not None:
            return f"<s>{_inline(match.group('strike'))}</s>"
        if match.group("italic") is not None:
            return f"<i>{_inline(match.group('italic'))}</i>"
        return f"<i>{_inline(match.group('italic_underscore'))}</i>"

    return _INLINE_RE.sub(replace, text)


def _code_block(lines: list[str], start: int, language: str) -> tuple[str, int]:
    collected: list[str] = []
    index = start + 1
    while index < len(lines) and _FENCE_RE.match(lines[index]) is None:
        collected.append(lines[index])
        index += 1
    if index < len(lines):
        index += 1
    body = "\n".join(collected)
    if language and _LANGUAGE_RE.match(language):
        return f'<pre><code class="language-{language}">{body}</code></pre>', index
    return f"<pre>{body}</pre>", index


def _table(lines: list[str], start: int) -> tuple[str, int]:
    rows: list[str] = []
    index = start
    while index < len(lines):
        line = lines[index]
        if _TABLE_SEPARATOR_RE.match(line.strip()):
            index += 1
            continue
        if not _TABLE_ROW_RE.match(line):
            break
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        rows.append(_inline(" · ".join(cell for cell in cells if cell)))
        index += 1
    return "\n".join(rows), index


def _quote(lines: list[str], start: int) -> tuple[str, int]:
    collected: list[str] = []
    index = start
    while index < len(lines):
        match = _QUOTE_RE.match(lines[index])
        if match is None:
            break
        collected.append(_inline(match.group("text")))
        index += 1
    body = "\n".join(collected)
    return f"<blockquote>{body}</blockquote>", index


def _safe_cut(piece: str, room: int) -> int:
    if len(piece) <= room:
        return len(piece)
    entity = _PARTIAL_ENTITY_RE.search(piece[:room])
    if entity is not None:
        return max(1, entity.start())
    return room


def _tokens(text: str) -> Iterator[tuple[str, str]]:
    position = 0
    for match in _TAG_TOKEN_RE.finditer(text):
        if match.start() > position:
            yield "text", text[position : match.start()]
        yield "tag", match.group(0)
        position = match.end()
    if position < len(text):
        yield "text", text[position:]


def _apply_tags(tags: list[tuple[str, str]], markup: str) -> list[tuple[str, str]]:
    result = list(tags)
    for match in _TAG_TOKEN_RE.finditer(markup):
        token = match.group(0)
        opening = _OPEN_TAG_RE.fullmatch(token)
        if opening is not None:
            result.append((opening.group("name"), token))
            continue
        closing = _CLOSE_TAG_RE.fullmatch(token)
        if closing is not None:
            name = closing.group("name")
            for position in range(len(result) - 1, -1, -1):
                if result[position][0] == name:
                    del result[position:]
                    break
    return result
