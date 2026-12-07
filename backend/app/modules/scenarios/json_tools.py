"""Разбор JSON-ответов LLM: терпим markdown-обёртку и текст вокруг объекта."""

import json
from typing import Any


def extract_json_object(raw: str) -> dict[str, Any] | None:
    """Достаёт JSON-объект из ответа модели; `None` — объекта в ответе нет."""
    text = raw.strip()
    if text.startswith("```"):
        text = text.strip("`")
        if text.lower().startswith("json"):
            text = text[4:]
    start = text.find("{")
    end = text.rfind("}")
    if start < 0 or end < start:
        return None
    try:
        payload = json.loads(text[start : end + 1])
    except ValueError:
        return None
    return payload if isinstance(payload, dict) else None
