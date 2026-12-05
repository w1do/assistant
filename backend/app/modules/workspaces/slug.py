"""Слаги Workspace: транслитерация и разрешение коллизий."""

import re

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.workspaces.models import Workspace

_TRANSLIT = {
    "а": "a",
    "б": "b",
    "в": "v",
    "г": "g",
    "д": "d",
    "е": "e",
    "ё": "e",
    "ж": "zh",
    "з": "z",
    "и": "i",
    "й": "y",
    "к": "k",
    "л": "l",
    "м": "m",
    "н": "n",
    "о": "o",
    "п": "p",
    "р": "r",
    "с": "s",
    "т": "t",
    "у": "u",
    "ф": "f",
    "х": "kh",
    "ц": "ts",
    "ч": "ch",
    "ш": "sh",
    "щ": "sch",
    "ъ": "",
    "ы": "y",
    "ь": "",
    "э": "e",
    "ю": "yu",
    "я": "ya",
}


def slugify(value: str) -> str:
    """Приводит название к slug: `Мой проект` → `moy-proekt`."""
    lowered = value.strip().lower()
    transliterated = "".join(_TRANSLIT.get(char, char) for char in lowered)
    slug = re.sub(r"[^a-z0-9]+", "-", transliterated).strip("-")
    return slug[:100] or "workspace"


async def unique_slug(session: AsyncSession, value: str) -> str:
    """Добавляет числовой суффикс, если slug уже занят."""
    base = slugify(value)
    candidate = base
    suffix = 2
    while await session.scalar(select(Workspace.id).where(Workspace.slug == candidate)):
        candidate = f"{base}-{suffix}"
        suffix += 1
    return candidate
