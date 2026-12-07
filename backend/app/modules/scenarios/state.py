"""Состояние диалога сценария: модель, интерфейс хранилища и реализации.

Движок не знает про Redis и Telegram: он работает с `DialogStateStore`. В бою
используется Redis (`RedisDialogStateStore`), в тестах — `MemoryDialogStateStore`
с управляемыми часами, поэтому TTL проверяется без сети и без спящих тестов.
"""

import json
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Protocol
from uuid import UUID

from app.modules.scenarios.schemas import AWAIT_INPUT_TTL_MINUTES
from app.shared.cache import Cache
from app.shared.enums import Channel

STATE_TTL_SECONDS = AWAIT_INPUT_TTL_MINUTES * 60
STATE_KEY_PREFIX = "scenario:dialog"


@dataclass(frozen=True)
class DialogKey:
    """Адрес диалога сценария: ассистент, канал и внешний идентификатор пользователя."""

    assistant_id: UUID
    channel: Channel
    external_user_id: str

    @property
    def redis_key(self) -> str:
        return f"{STATE_KEY_PREFIX}:{self.assistant_id}:{self.channel}:{self.external_user_id}"


@dataclass
class DialogState:
    """Текущая нода, ожидание ввода и собранные поля заявки."""

    scenario_id: UUID
    node_id: str
    awaiting_input: bool = False
    collected_fields: dict[str, str] = field(default_factory=dict)

    def to_json(self) -> str:
        return json.dumps(
            {
                "scenario_id": str(self.scenario_id),
                "node_id": self.node_id,
                "awaiting_input": self.awaiting_input,
                "collected_fields": self.collected_fields,
            },
            ensure_ascii=False,
        )

    @classmethod
    def from_json(cls, raw: str) -> "DialogState | None":
        """Битое или чужое значение в Redis не роняет диалог: считаем его сброшенным."""
        try:
            payload = json.loads(raw)
        except ValueError:
            return None
        if not isinstance(payload, dict):
            return None
        try:
            scenario_id = UUID(str(payload["scenario_id"]))
            node_id = str(payload["node_id"])
        except (KeyError, ValueError):
            return None
        raw_fields = payload.get("collected_fields")
        fields = (
            {str(key): str(value) for key, value in raw_fields.items()}
            if isinstance(raw_fields, dict)
            else {}
        )
        return cls(
            scenario_id=scenario_id,
            node_id=node_id,
            awaiting_input=bool(payload.get("awaiting_input", False)),
            collected_fields=fields,
        )


class DialogStateStore(Protocol):
    """Хранилище состояния диалога: движок работает только через него."""

    async def load(self, key: DialogKey) -> DialogState | None: ...

    async def save(self, key: DialogKey, state: DialogState) -> None: ...

    async def clear(self, key: DialogKey) -> None: ...


class RedisDialogStateStore:
    """Состояние в Redis с TTL ожидания ввода; истёкшая запись — сброс сценария."""

    def __init__(self, cache: Cache, *, ttl_seconds: int = STATE_TTL_SECONDS) -> None:
        self._cache = cache
        self._ttl_seconds = ttl_seconds

    async def load(self, key: DialogKey) -> DialogState | None:
        raw = await self._cache.get(key.redis_key)
        return DialogState.from_json(raw) if raw is not None else None

    async def save(self, key: DialogKey, state: DialogState) -> None:
        await self._cache.set(key.redis_key, state.to_json(), self._ttl_seconds)

    async def clear(self, key: DialogKey) -> None:
        await self._cache.delete(key.redis_key)


class MemoryDialogStateStore:
    """In-memory хранилище с TTL и подменяемыми часами — для тестов движка."""

    def __init__(
        self,
        *,
        ttl_seconds: int = STATE_TTL_SECONDS,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._ttl_seconds = ttl_seconds
        self._clock = clock
        self._items: dict[DialogKey, tuple[DialogState, float]] = {}

    async def load(self, key: DialogKey) -> DialogState | None:
        item = self._items.get(key)
        if item is None:
            return None
        state, expires_at = item
        if expires_at <= self._clock():
            self._items.pop(key, None)
            return None
        return state

    async def save(self, key: DialogKey, state: DialogState) -> None:
        self._items[key] = (state, self._clock() + self._ttl_seconds)

    async def clear(self, key: DialogKey) -> None:
        self._items.pop(key, None)
