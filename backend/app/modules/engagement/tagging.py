"""LLM-тегирование пользователей бота: промпт и разбор ответа."""

import json
import re

from app.modules.engagement.schemas import normalize_tags

TAGGING_PROMPT = (
    "Ты — аналитик клиентских обращений. По сообщениям пользователя верни JSON-массив "
    "из 1–5 коротких тегов (одно-два слова, русский язык, нижний регистр). "
    "Примеры тегов: доставка, оплата, возврат, консультация, жалоба, vip. "
    "Ответ — только JSON-массив строк, без пояснений."
)

_JSON_ARRAY = re.compile(r"\[.*\]", re.DOTALL)


def build_tagging_messages(texts: list[str]) -> list[dict[str, str]]:
    joined = "\n".join(text.strip() for text in texts if text.strip())[:4000]
    return [
        {"role": "system", "content": TAGGING_PROMPT},
        {"role": "user", "content": joined},
    ]


def parse_tags(answer: str) -> list[str]:
    match = _JSON_ARRAY.search(answer or "")
    if match is None:
        return []
    try:
        data = json.loads(match.group(0))
    except json.JSONDecodeError:
        return []
    if not isinstance(data, list):
        return []
    return normalize_tags([str(item) for item in data])[:5]
