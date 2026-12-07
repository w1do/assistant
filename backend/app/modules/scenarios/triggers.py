"""Детерминированный матчинг триггерных фраз до вызова LLM-классификатора.

Сценарий может задать слова и фразы, по которым запускается без модели. Текст и
фразы сравниваются после нормализации: нижний регистр, «ё» → «е», пунктуация
заменяется пробелами, пробелы схлопнуты. Уровни совпадения: точное (1.0), фраза
целиком из отдельных слов (0.9), фраза с начала слова (0.7). Последний уровень
срабатывает, когда фраза начинается с начала слова и может заканчиваться внутри
него или на его конце: «заказ» в «заказать», «скидк» в «скидка». Внутри другого
слова фраза не ищется, поэтому «цена» не срабатывает на «сценарий». Такое
совпадение ищется только у фраз не короче `MIN_SUBSTRING_PHRASE_LENGTH`, чтобы
«да» не срабатывала на «удалённый».

Дальше маршрутизация берёт сценарий по приоритету активации, вес — tie-breaker.
Массив триггеров приходит из `Scenario.triggers`; граф для матчинга не нужен.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol
from uuid import UUID

EXACT_WEIGHT = 1.0
WORDS_WEIGHT = 0.9
SUBSTRING_WEIGHT = 0.7
MIN_SUBSTRING_PHRASE_LENGTH = 4

_NON_WORD = re.compile(r"[^\w\s]+")
_SPACES = re.compile(r"\s+")


class ScenarioWithTriggers(Protocol):
    """Минимум сценария для матчинга: идентификатор и его триггерные фразы."""

    @property
    def scenario_id(self) -> UUID: ...

    @property
    def triggers(self) -> Sequence[str]: ...


@dataclass(frozen=True)
class TriggerMatch:
    """Совпадение: сценарий, вес и фраза, по которой оно сработало."""

    scenario_id: UUID
    weight: float
    phrase: str


def normalize_text(text: str) -> str:
    """Текст для сравнения: нижний регистр, ё → е, без пунктуации и лишних пробелов."""
    lowered = text.lower().replace("ё", "е")
    words = _NON_WORD.sub(" ", lowered)
    return _SPACES.sub(" ", words).strip()


def _match_weight(phrase: str, text: str, padded: str) -> float:
    if not phrase:
        return 0.0
    if phrase == text:
        return EXACT_WEIGHT
    if f" {phrase} " in padded:
        return WORDS_WEIGHT
    if len(phrase) >= MIN_SUBSTRING_PHRASE_LENGTH and _starts_word(text, phrase):
        return SUBSTRING_WEIGHT
    return 0.0


def _starts_word(text: str, phrase: str) -> bool:
    """Есть ли вхождение фразы с начала слова: в начале текста или после пробела.

    Конец фразы может приходиться на середину слова; начало посреди другого слова
    совпадением не считается. Нормализованный текст состоит из слов и одиночных
    пробелов, поэтому граница слова — это пробел или начало текста.
    """
    start = text.find(phrase)
    while start != -1:
        if start == 0 or text[start - 1] == " ":
            return True
        start = text.find(phrase, start + 1)
    return False


def match_triggers(text: str, scenarios: Sequence[ScenarioWithTriggers]) -> list[TriggerMatch]:
    """Совпадения по всем сценариям: у каждого — его лучшая фраза и её вес."""
    normalized = normalize_text(text)
    if not normalized:
        return []
    padded = f" {normalized} "
    matches: list[TriggerMatch] = []
    for scenario in scenarios:
        best: tuple[float, str] | None = None
        for raw in scenario.triggers:
            phrase = normalize_text(raw)
            weight = _match_weight(phrase, normalized, padded)
            if weight and (best is None or weight > best[0]):
                best = (weight, phrase)
        if best is not None:
            matches.append(
                TriggerMatch(scenario_id=scenario.scenario_id, weight=best[0], phrase=best[1])
            )
    return matches
