"""JSON-схема v1 графа сценария и схемы API конструктора ответов.

Схема графа версионируется через `meta.schema_version`. Сейчас поддерживается только
версия «1»: узел — это текст ответа, кнопки, действие и позиция на холсте, связь —
режим «ждать ввод» либо «продолжить сразу» и условие ветвления. Документ без
`schema_version` читается как v1 (первая версия схемы), незнакомая версия отклоняется
до появления миграции на чтении.
"""

from collections.abc import Iterable
from datetime import datetime
from enum import StrEnum
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.core.errors import ValidationFailedError
from app.core.modules.registry import (
    MESSAGE_NODE_TYPE,
    registered_scenario_node_types,
    scenario_node_definition,
)
from app.shared.enums import ScenarioStatus
from app.shared.schemas import APIModel

SCHEMA_VERSION = "1"
MAX_NODE_TEXT_LENGTH = 1024
MAX_BUTTONS_PER_NODE = 6
MAX_BUTTON_LABEL_LENGTH = 64
AWAIT_INPUT_TTL_MINUTES = 15
MAX_TRIGGERS_PER_SCENARIO = 30
MIN_TRIGGER_LENGTH = 2
MAX_TRIGGER_LENGTH = 64

NodeId = Annotated[str, Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")]


def normalize_triggers(raw: Iterable[str]) -> list[str]:
    """Триггеры в виде хранения: без краёв, нижний регистр, один пробел, без дублей."""
    phrases: list[str] = []
    seen: set[str] = set()
    for item in raw:
        phrase = " ".join(item.split()).lower()
        if not phrase or phrase in seen:
            continue
        phrases.append(phrase)
        seen.add(phrase)
    return phrases


def validate_triggers(raw: Iterable[str]) -> list[str]:
    """Нормализует список и проверяет лимиты; `ValueError` в схеме даёт 422."""
    phrases = normalize_triggers(raw)
    if len(phrases) > MAX_TRIGGERS_PER_SCENARIO:
        raise ValueError(
            f"Триггеров не может быть больше {MAX_TRIGGERS_PER_SCENARIO}: получено {len(phrases)}"
        )
    for phrase in phrases:
        if not MIN_TRIGGER_LENGTH <= len(phrase) <= MAX_TRIGGER_LENGTH:
            raise ValueError(
                f"Длина триггера «{phrase}» должна быть от {MIN_TRIGGER_LENGTH} "
                f"до {MAX_TRIGGER_LENGTH} символов"
            )
    return phrases


class GraphModel(BaseModel):
    """Строгая база схемы графа: лишние поля запрещены."""

    model_config = ConfigDict(extra="forbid")


class NodeActionKind(StrEnum):
    """Действие после ответа ноды."""

    NONE = "none"
    HANDOFF = "handoff"
    COLLECT_CONTACT = "collect_contact"
    COLLECT_LEAD = "collect_lead"


class EdgeMode(StrEnum):
    """Режим связи: ждать ответ пользователя или продолжить сразу."""

    AWAIT_INPUT = "await_input"
    CONTINUE = "continue"


class ScenarioAction(GraphModel):
    kind: NodeActionKind = NodeActionKind.NONE


class ScenarioButton(GraphModel):
    id: NodeId
    label: str = Field(min_length=1, max_length=MAX_BUTTON_LABEL_LENGTH)

    @field_validator("label")
    @classmethod
    def _strip_label(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Подпись кнопки не может быть пустой")
        return value


class NodePosition(GraphModel):
    x: float = 0.0
    y: float = 0.0


class ScenarioNode(GraphModel):
    """Нода графа: «message» ядра или тип, объявленный установленным модулем.

    `data` — данные ноды модуля; ядро проверяет их схемой, которую модуль
    зарегистрировал вместе с типом.
    """

    id: NodeId
    type: str = MESSAGE_NODE_TYPE
    data: dict[str, Any] = Field(default_factory=dict)
    text: str = Field(default="", max_length=MAX_NODE_TEXT_LENGTH)
    buttons: list[ScenarioButton] = Field(default_factory=list, max_length=MAX_BUTTONS_PER_NODE)
    action: ScenarioAction = Field(default_factory=ScenarioAction)
    position: NodePosition = Field(default_factory=NodePosition)

    @field_validator("type")
    @classmethod
    def _check_type(cls, value: str) -> str:
        if value not in registered_scenario_node_types():
            raise ValueError(f"Тип ноды «{value}» не зарегистрирован")
        return value

    @model_validator(mode="after")
    def _check_module_data(self) -> "ScenarioNode":
        """Данные ноды модуля проверяются схемой, объявленной модулем."""
        if self.type == MESSAGE_NODE_TYPE:
            return self
        definition = scenario_node_definition(self.type)
        if definition is not None and definition.schema is not None:
            definition.schema.model_validate(self.data)
        return self


class ScenarioEdgeCondition(GraphModel):
    button_id: NodeId | None = None
    intent: str | None = Field(default=None, max_length=255)


class ScenarioEdge(GraphModel):
    id: NodeId
    source: NodeId
    target: NodeId
    mode: EdgeMode = EdgeMode.AWAIT_INPUT
    condition: ScenarioEdgeCondition | None = None


class ScenarioMeta(GraphModel):
    schema_version: Literal["1"] = "1"
    start_node_id: NodeId | None = None
    fallback_node_id: NodeId | None = None

    @field_validator("start_node_id", "fallback_node_id", mode="before")
    @classmethod
    def _blank_to_none(cls, value: Any) -> Any:
        if isinstance(value, str) and not value.strip():
            return None
        return value


class ScenarioGraph(GraphModel):
    """Граф сценария v1: ноды, связи и метаданные холста."""

    nodes: list[ScenarioNode] = Field(default_factory=list)
    edges: list[ScenarioEdge] = Field(default_factory=list)
    meta: ScenarioMeta


def parse_graph(payload: dict[str, Any] | None) -> ScenarioGraph | None:
    """Разбирает сохранённый граф, проставляя версию схемы для документов без неё."""
    if payload is None:
        return None
    if not isinstance(payload, dict):
        raise ValidationFailedError("Граф сценария должен быть объектом JSON")
    meta = payload.get("meta")
    meta = dict(meta) if isinstance(meta, dict) else {}
    version = str(meta.get("schema_version") or SCHEMA_VERSION)
    if version != SCHEMA_VERSION:
        raise ValidationFailedError(f"Версия схемы графа {version} не поддерживается")
    return ScenarioGraph.model_validate({**payload, "meta": {**meta, "schema_version": "1"}})


class ValidationIssue(APIModel):
    """Проблема графа: стабильный код, текст для человека и нода для перехода в UI."""

    code: str
    message: str
    node_id: str | None = None
    edge_id: str | None = None


class ScenarioCreate(APIModel):
    name: str = Field(min_length=1, max_length=255)
    priority: int = Field(default=0, ge=0, le=100)
    triggers: list[str] = Field(default_factory=list)

    @field_validator("name")
    @classmethod
    def _strip_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Имя сценария не может быть пустым")
        return value

    @field_validator("triggers")
    @classmethod
    def _normalize_trigger_list(cls, value: list[str]) -> list[str]:
        return validate_triggers(value)


class ScenarioUpdate(APIModel):
    name: str | None = Field(default=None, min_length=1, max_length=255)
    priority: int | None = Field(default=None, ge=0, le=100)
    triggers: list[str] | None = None
    graph: ScenarioGraph | None = None

    @field_validator("name")
    @classmethod
    def _strip_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if not value:
            raise ValueError("Имя сценария не может быть пустым")
        return value

    @field_validator("triggers")
    @classmethod
    def _normalize_trigger_list(cls, value: list[str] | None) -> list[str] | None:
        """Пустой список очищает триггеры, отсутствие поля — не меняет их."""
        if value is None:
            return None
        return validate_triggers(value)


class ScenarioRead(APIModel):
    id: UUID
    workspace_id: UUID
    name: str
    status: ScenarioStatus
    current_version: int
    priority: int
    triggers: list[str] = Field(default_factory=list)
    is_read_only: bool = False
    created_by_id: UUID | None = None
    created_at: datetime
    updated_at: datetime


class ScenarioDetail(ScenarioRead):
    """Сценарий с черновиком, активной опубликованной версией и предупреждениями графа."""

    draft_graph: ScenarioGraph | None = None
    active_graph: ScenarioGraph | None = None
    validation: list[ValidationIssue] = Field(default_factory=list)


class ScenarioTemplateRead(APIModel):
    """Заготовка сценария из каталога: промпт для оператора и эталонный граф."""

    id: str
    title: str
    description: str
    prompt: str
    graph: ScenarioGraph


class ScenarioGenerateRequest(APIModel):
    prompt: str = Field(min_length=1, max_length=2000)
    name: str | None = Field(default=None, min_length=1, max_length=255)

    @field_validator("prompt")
    @classmethod
    def _strip_prompt(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Промпт не может быть пустым")
        return value

    @field_validator("name")
    @classmethod
    def _strip_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if not value:
            raise ValueError("Имя сценария не может быть пустым")
        return value


class ScenarioGeneratedDraft(APIModel):
    """Результат AI-генерации: сохранённый черновик и предупреждения валидатора."""

    scenario: ScenarioRead
    draft_graph: ScenarioGraph
    warnings: list[ValidationIssue] = Field(default_factory=list)
    attempts: int


class ScenarioVersionRead(APIModel):
    id: UUID
    scenario_id: UUID
    version_number: int
    graph: ScenarioGraph
    created_by_id: UUID | None = None
    created_at: datetime


class ScenarioActivationRead(APIModel):
    id: UUID
    workspace_id: UUID
    assistant_id: UUID
    scenario_id: UUID
    scenario_name: str
    scenario_status: ScenarioStatus
    position: int
    is_enabled: bool
    created_at: datetime


class ScenarioActivationUpdate(APIModel):
    is_enabled: bool


class ScenarioActivationOrderUpdate(APIModel):
    scenario_ids: list[UUID] = Field(min_length=1, max_length=100)


class ScenarioApplyRequest(APIModel):
    assistant_id: UUID


class ScenarioApplyResult(APIModel):
    """Применение черновика к ассистенту: активация без публикации."""

    scenario: ScenarioDetail
    activation: ScenarioActivationRead
