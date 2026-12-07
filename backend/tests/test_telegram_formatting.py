"""Конвертация markdown в HTML Telegram и разбиение длинных сообщений."""

import re

from app.modules.telegram.formatting import (
    TELEGRAM_MESSAGE_LIMIT,
    markdown_to_plain,
    markdown_to_telegram_html,
    split_message_html,
)

TAG_RE = re.compile(r"</?([a-zA-Z][a-zA-Z0-9]*)[^>]*>")


def assert_balanced(chunks: list[str]) -> None:
    """В каждой части теги закрыты и вложены в правильном порядке."""
    for chunk in chunks:
        stack: list[str] = []
        for match in TAG_RE.finditer(chunk):
            name = match.group(1)
            if match.group(0).startswith("</"):
                assert stack and stack[-1] == name, chunk
                stack.pop()
            else:
                stack.append(name)
        assert stack == [], chunk


def test_bold_italic_and_strike() -> None:
    text = "**жирный**, *курсив*, _курсив_ и ~~зачёркнутый~~"
    assert markdown_to_telegram_html(text) == (
        "<b>жирный</b>, <i>курсив</i>, <i>курсив</i> и <s>зачёркнутый</s>"
    )
    assert markdown_to_telegram_html("__важно__") == "<b>важно</b>"


def test_fenced_code_with_language() -> None:
    text = "```python\nprint(1 < 2)\n```"
    assert markdown_to_telegram_html(text) == (
        '<pre><code class="language-python">print(1 &lt; 2)</code></pre>'
    )


def test_fenced_code_without_language() -> None:
    assert markdown_to_telegram_html("```\nбез языка\n```") == "<pre>без языка</pre>"


def test_inline_code_keeps_markers_inside() -> None:
    assert markdown_to_telegram_html("Код `**не жирный**`") == "Код <code>**не жирный**</code>"


def test_link_escapes_url_attribute() -> None:
    text = '[ссылка](https://example.com/?a=1&b="2")'
    assert markdown_to_telegram_html(text) == (
        '<a href="https://example.com/?a=1&amp;b=&quot;2&quot;">ссылка</a>'
    )


def test_special_characters_are_escaped() -> None:
    assert markdown_to_telegram_html("цена < 100 и A & B") == "цена &lt; 100 и A &amp; B"
    assert markdown_to_telegram_html("<b>html</b>") == "&lt;b&gt;html&lt;/b&gt;"


def test_unpaired_markers_stay_text_without_tags() -> None:
    text = "Непарные **маркеры и *звёздочки"
    assert markdown_to_telegram_html(text) == text


def test_table_becomes_plain_rows() -> None:
    text = "| Товар | Цена |\n|---|---|\n| Чай | 100 |"
    assert markdown_to_telegram_html(text) == "Товар · Цена\nЧай · 100"


def test_heading_becomes_bold_line() -> None:
    assert markdown_to_telegram_html("# Итог\nдальше") == "<b>Итог</b>\nдальше"


def test_lists_quotes_and_rules() -> None:
    text = "- один\n  - вложенный\n1. номер\n> цитата\n---"
    assert markdown_to_telegram_html(text) == (
        "• один\n  • вложенный\n• номер\n<blockquote>цитата</blockquote>\n─────"
    )


def test_plain_removes_markers_and_keeps_text() -> None:
    assert markdown_to_plain("**Жирный** и [ссылка](https://example.com)") == (
        "Жирный и ссылка (https://example.com)"
    )
    assert markdown_to_plain("```\nкод\n```") == "код"


def test_short_message_is_not_split() -> None:
    assert split_message_html("<b>коротко</b>") == ["<b>коротко</b>"]


def test_long_message_is_split_into_valid_parts() -> None:
    text = "\n".join(f"- Пункт {index} с **жирным** и `кодом`" for index in range(400))
    chunks = split_message_html(markdown_to_telegram_html(text))

    assert len(chunks) > 1
    assert all(len(chunk) <= TELEGRAM_MESSAGE_LIMIT for chunk in chunks)
    assert_balanced(chunks)
    assert "".join(chunks).count("Пункт") == 400


def test_long_single_line_is_split_without_breaking_tags() -> None:
    chunks = split_message_html(markdown_to_telegram_html("**Жирный** " + "Слово " * 2000))

    assert len(chunks) > 1
    assert all(len(chunk) <= TELEGRAM_MESSAGE_LIMIT for chunk in chunks)
    assert_balanced(chunks)
    assert chunks[0].startswith("<b>Жирный</b>")
    assert "".join(chunks).count("Слово") == 2000


def test_split_reopens_tags_of_block_on_line_boundaries() -> None:
    chunks = split_message_html("<pre>первая\nвторая\nтретья</pre>", limit=20)

    assert chunks == ["<pre>первая</pre>", "<pre>вторая</pre>", "<pre>третья</pre>"]
    assert_balanced(chunks)
