"""Классификатор интентов: LLM определяет сценарий по смыслу, с кэшем и таймаутом.

Модель отвечает строгим JSON `{"scenario_id": "<id>" | null, "confidence": 0..1}`;
если подходят несколько сценариев, id возвращаются списком. Выбор из совпадений —
по приоритету оператора (`ScenarioActivation.position`), уверенность — только
tie-breaker. Любая ошибка или таймаут LLM не показываются пользователю: диалог
продолжается по базе знаний.
"""

import asyncio
import hashlib
import json
import logging
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.core.config import Settings
from app.core.errors import AppError
from app.modules.scenarios.schemas import ScenarioGraph
from app.shared.cache import Cache
from app.shared.llm.base import ChatModel

logger = logging.getLogger(__name__)

INTENT_CACHE_PREFIX = "scenario:intent"

CLASSIFIER_PROMPT = (
    "Ты — маршрутизатор ответов Telegram-бота. Определи по смыслу, к какому сценарию "
    "относится сообщение пользователя. Сценарии перечислены в порядке приоритета "
    "оператора: первый важнее остальных. Отвечай строго одним JSON-объектом без "
    'пояснений: {"scenario_id": "<id>" | null, "confidence": 0.0-1.0}. '
    "Если подходят несколько сценариев, верни их id списком в порядке уверенности. "
    "Если ни один не подходит — scenario_id: null и confidence: 0."
)

EDGE_PROMPT = (
    "Выбери ветку диалога по смыслу сообщения пользователя. Варианты: {options}. "
    'Ответь строго одним JSON-объектом без пояснений: {{"intent": "<вариант>" | null}}.'
)


@dataclass(frozen=True)
class ScenarioCandidate:
    """Опубликованный и включённый у ассистента сценарий с активной версией."""

    scenario_id: UUID
    name: str
    position: int
    graph: ScenarioGraph


@dataclass(frozen=True)
class IntentMatch:
    scenario_id: UUID
    confidence: float


@dataclass(frozen=True)
class RoutingDecision:
    """Результат классификации: выбранный сценарий и все совпадения для лога."""

    selected: ScenarioCandidate | None
    matches: tuple[IntentMatch, ...]
    confidence: float = 0.0
    degraded: bool = False
    from_cache: bool = False


class _ClassifierAnswer(BaseModel):
    model_config = ConfigDict(extra="ignore")

    scenario_id: str | list[str] | None = None
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)


def select_scenario(
    candidates: list[ScenarioCandidate], matches: tuple[IntentMatch, ...]
) -> ScenarioCandidate | None:
    """Приоритет оператора решает, уверенность — только при равном приоритете."""
    confidence_by_id = {match.scenario_id: match.confidence for match in matches}
    ordered = sorted(
        candidates,
        key=lambda item: (item.position, -confidence_by_id.get(item.scenario_id, 0.0)),
    )
    return next(
        (candidate for candidate in ordered if candidate.scenario_id in confidence_by_id),
        None,
    )


def _extract_json(raw: str) -> dict[str, Any] | None:
    """Достаёт JSON-объект из ответа модели, терпя markdown-обёртку."""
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


def _parse_answer(raw: str) -> tuple[IntentMatch, ...] | None:
    """`None` — ответ не разобрался, пустой кортеж — модель не нашла сценарий."""
    payload = _extract_json(raw)
    if payload is None:
        return None
    try:
        answer = _ClassifierAnswer.model_validate(payload)
    except ValidationError:
        return None
    value = answer.scenario_id
    raw_ids = [value] if isinstance(value, str) else list(value or [])
    matches: list[IntentMatch] = []
    for raw_id in raw_ids:
        try:
            scenario_id = UUID(raw_id)
        except (AttributeError, ValueError):
            continue
        matches.append(IntentMatch(scenario_id=scenario_id, confidence=answer.confidence))
    return tuple(matches)


def _build_classifier_messages(
    text: str, candidates: list[ScenarioCandidate]
) -> list[dict[str, str]]:
    lines = "\n".join(
        f"- id={candidate.scenario_id}: «{candidate.name}»" for candidate in candidates
    )
    return [
        {"role": "system", "content": f"{CLASSIFIER_PROMPT}\n{lines}"},
        {"role": "user", "content": text},
    ]


class IntentClassifier:
    """Определяет сценарий по смыслу и кэширует результат по тексту и набору сценариев."""

    def __init__(
        self,
        *,
        chat: ChatModel,
        model: str,
        cache: Cache,
        settings: Settings,
    ) -> None:
        self._chat = chat
        self._model = model
        self._cache = cache
        self._settings = settings

    async def classify(
        self,
        text: str,
        candidates: list[ScenarioCandidate],
        *,
        assistant_id: UUID,
    ) -> RoutingDecision:
        if not candidates:
            return RoutingDecision(selected=None, matches=())
        cache_key = self._cache_key(assistant_id, text, candidates)
        cached = await self._cache.get(cache_key)
        if cached is not None:
            matches = self._parse_cached(cached)
            if matches is not None:
                return self._decision(candidates, matches, from_cache=True)

        matches = await self._ask(text, candidates)
        if matches is None:
            return RoutingDecision(selected=None, matches=(), degraded=True)
        await self._cache.set(
            cache_key,
            json.dumps(
                [
                    {"scenario_id": str(match.scenario_id), "confidence": match.confidence}
                    for match in matches
                ]
            ),
            self._settings.scenario_intent_cache_ttl_seconds,
        )
        return self._decision(candidates, matches)

    def _decision(
        self,
        candidates: list[ScenarioCandidate],
        matches: tuple[IntentMatch, ...],
        *,
        from_cache: bool = False,
    ) -> RoutingDecision:
        threshold = self._settings.scenario_intent_min_confidence
        accepted = tuple(match for match in matches if match.confidence >= threshold)
        selected = select_scenario(candidates, accepted)
        confidence = 0.0
        if selected is not None:
            confidence = next(
                match.confidence for match in accepted if match.scenario_id == selected.scenario_id
            )
        return RoutingDecision(
            selected=selected,
            matches=accepted,
            confidence=confidence,
            from_cache=from_cache,
        )

    async def _ask(
        self, text: str, candidates: list[ScenarioCandidate]
    ) -> tuple[IntentMatch, ...] | None:
        messages = _build_classifier_messages(text, candidates)
        try:
            async with asyncio.timeout(self._settings.scenario_intent_timeout_seconds):
                answer = await self._chat.chat(messages, model=self._model)
        except (TimeoutError, AppError) as exc:
            logger.warning("Классификатор интентов недоступен: %s", type(exc).__name__)
            return None
        matches = _parse_answer(answer)
        if matches is None:
            logger.warning("Классификатор интентов вернул не JSON — отвечаем по базе знаний")
        return matches

    @staticmethod
    def _cache_key(assistant_id: UUID, text: str, candidates: list[ScenarioCandidate]) -> str:
        scenario_ids = ",".join(sorted(str(candidate.scenario_id) for candidate in candidates))
        digest = hashlib.sha256(f"{text.strip()}\n{scenario_ids}".encode()).hexdigest()
        return f"{INTENT_CACHE_PREFIX}:{assistant_id}:{digest}"

    @staticmethod
    def _parse_cached(raw: str) -> tuple[IntentMatch, ...] | None:
        try:
            payload = json.loads(raw)
        except ValueError:
            return None
        if not isinstance(payload, list):
            return None
        matches: list[IntentMatch] = []
        for item in payload:
            if not isinstance(item, dict):
                return None
            try:
                matches.append(
                    IntentMatch(
                        scenario_id=UUID(str(item["scenario_id"])),
                        confidence=float(item["confidence"]),
                    )
                )
            except (KeyError, TypeError, ValueError):
                return None
        return tuple(matches)


class SemanticEdgeMatcher:
    """Выбор ветки по смыслу, когда пользователь написал текст вместо кнопки."""

    def __init__(self, *, chat: ChatModel, model: str, settings: Settings) -> None:
        self._chat = chat
        self._model = model
        self._settings = settings

    async def __call__(self, text: str, options: list[str]) -> str | None:
        if not options:
            return None
        prompt = EDGE_PROMPT.format(options=", ".join(options))
        try:
            async with asyncio.timeout(self._settings.scenario_intent_timeout_seconds):
                answer = await self._chat.chat(
                    [
                        {"role": "system", "content": prompt},
                        {"role": "user", "content": text},
                    ],
                    model=self._model,
                )
        except (TimeoutError, AppError) as exc:
            logger.warning("Выбор ветки по смыслу недоступен: %s", type(exc).__name__)
            return None
        payload = _extract_json(answer)
        if payload is None:
            return None
        value = payload.get("intent")
        return value if isinstance(value, str) and value in options else None
