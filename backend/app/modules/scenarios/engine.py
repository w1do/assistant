"""Интерпретатор графа сценария: старт, переходы и ожидание ввода.

Движок — чистый сервис: граф на входе, состояние в `DialogStateStore`, ответы
нод на выходе. Ни Redis, ни Telegram, ни базы данных здесь нет, поэтому весь
сценарий прогоняется в тестах на `MemoryDialogStateStore`.
"""

import logging
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

from app.core.errors import AppError
from app.core.modules.registry import (
    MESSAGE_NODE_TYPE,
    NodeExecution,
    ScenarioNodeExecutor,
    scenario_node_definition,
)
from app.modules.scenarios.schemas import (
    EdgeMode,
    NodeActionKind,
    ScenarioEdge,
    ScenarioGraph,
    ScenarioNode,
)
from app.modules.scenarios.state import DialogKey, DialogState, DialogStateStore

logger = logging.getLogger(__name__)

# Защита от цикла «продолжить сразу»: цепочка длиннее числа нод не исполняется.
MAX_CONTINUE_STEPS = 100

COLLECT_ACTIONS = frozenset({NodeActionKind.COLLECT_CONTACT, NodeActionKind.COLLECT_LEAD})

IntentMatcher = Callable[[str, Sequence[str]], Awaitable[str | None]]


def _node_action(value: str) -> NodeActionKind:
    """Действие из ответа модуля; незнакомое значение — без действия."""
    try:
        return NodeActionKind(value)
    except ValueError:
        return NodeActionKind.NONE


@dataclass(frozen=True)
class NodeOutput:
    """Ответ ноды: текст и кнопки для отправки в чат.

    `buttons` — кнопки сценария (id, подпись), ядро маркирует их `scn:<id>`.
    `direct_buttons` — кнопки модуля (подпись, готовые callback_data).
    """

    node_id: str
    text: str
    buttons: tuple[tuple[str, str], ...] = ()
    direct_buttons: tuple[tuple[str, str], ...] = ()
    action: NodeActionKind = NodeActionKind.NONE


@dataclass
class EngineResult:
    """Что показать пользователю и куда двигаться дальше."""

    outputs: list[NodeOutput] = field(default_factory=list)
    state: DialogState | None = None
    collected: dict[str, str] = field(default_factory=dict)
    collected_fields: dict[str, str] = field(default_factory=dict)
    handoff: bool = False
    finished: bool = False
    dead_end: bool = False


class ScenarioEngine:
    """Исполняет граф: старт, переходы по кнопке и смыслу, тупики и TTL.

    Ноды, объявленные модулями, отдаются хуку модуля: `node_executors` — только
    включённые у ассистента модули. Если хука нет (модуль выключен), нода ведёт себя
    как обычная текстовая — сценарий не падает.
    """

    def __init__(
        self,
        store: DialogStateStore,
        *,
        node_executors: dict[str, ScenarioNodeExecutor] | None = None,
        node_context: Any = None,
    ) -> None:
        self._store = store
        # None — движок берёт хуки из реестра модулей (когда включённость не важна).
        self._node_executors = node_executors
        self._node_context = node_context

    async def start(
        self,
        graph: ScenarioGraph,
        *,
        scenario_id: UUID,
        key: DialogKey,
        node_id: str | None = None,
    ) -> EngineResult:
        """Запускает сценарий со стартовой или явно указанной (fallback) ноды."""
        start_id = node_id or graph.meta.start_node_id
        node = self._node(graph, start_id)
        if node is None:
            await self._store.clear(key)
            return EngineResult(finished=True, dead_end=True)
        state = DialogState(scenario_id=scenario_id, node_id=node.id)
        return await self._enter(graph, node, state, key)

    async def advance(
        self,
        graph: ScenarioGraph,
        *,
        state: DialogState,
        key: DialogKey,
        text: str | None = None,
        button_id: str | None = None,
        intent_matcher: IntentMatcher | None = None,
    ) -> EngineResult:
        """Переход по ответу пользователя: кнопка точнее, смыслу — через matcher."""
        node = self._node(graph, state.node_id)
        if node is None:
            # Сценарий переопубликован или удалён: состояние недействительно.
            await self._store.clear(key)
            return EngineResult(finished=True, dead_end=True)

        collected: dict[str, str] = {}
        value = (text or "").strip()
        if node.action.kind in COLLECT_ACTIONS and value:
            state.collected_fields[node.id] = value
            collected[node.id] = value

        edge = await self._next_edge(
            graph, node, text=value, button_id=button_id, intent_matcher=intent_matcher
        )
        if edge is None:
            state.awaiting_input = False
            await self._store.clear(key)
            return EngineResult(
                state=state,
                collected=collected,
                collected_fields=dict(state.collected_fields),
                finished=True,
                dead_end=True,
            )
        target = self._node(graph, edge.target)
        if target is None:
            state.awaiting_input = False
            await self._store.clear(key)
            return EngineResult(
                state=state,
                collected=collected,
                collected_fields=dict(state.collected_fields),
                finished=True,
                dead_end=True,
            )

        state.awaiting_input = False
        result = await self._enter(graph, target, state, key)
        result.collected = collected
        result.collected_fields = dict(state.collected_fields)
        return result

    async def _enter(
        self,
        graph: ScenarioGraph,
        node: ScenarioNode,
        state: DialogState,
        key: DialogKey,
    ) -> EngineResult:
        """Показывает ноду и проходит цепочку «продолжить сразу» до ожидания ввода."""
        result = EngineResult()
        for _ in range(MAX_CONTINUE_STEPS):
            execution = await self._execute_node(node)
            output = (
                self._message_output(node)
                if execution is None
                else NodeOutput(
                    node_id=node.id,
                    text=execution.text,
                    buttons=execution.buttons,
                    direct_buttons=execution.direct_buttons,
                    action=_node_action(execution.action),
                )
            )
            result.outputs.append(output)
            if output.action is NodeActionKind.HANDOFF:
                result.handoff = True
            if node.action.kind is NodeActionKind.HANDOFF:
                result.handoff = True

            continue_edge = self._edge(graph, node, EdgeMode.CONTINUE)
            if continue_edge is not None:
                next_node = self._node(graph, continue_edge.target)
                if next_node is None:
                    break
                node = next_node
                continue

            if node.action.kind in COLLECT_ACTIONS or self._has_await_edges(graph, node):
                state.node_id = node.id
                state.awaiting_input = True
                result.state = state
                result.collected_fields = dict(state.collected_fields)
                await self._store.save(key, state)
                return result

            # Тупик: исходящих связей нет, сценарий завершён.
            state.awaiting_input = False
            state.node_id = node.id
            result.state = state
            result.collected_fields = dict(state.collected_fields)
            result.finished = True
            await self._store.clear(key)
            return result

        # Цепочка «продолжить сразу» зациклилась — сбрасываем диалог.
        await self._store.clear(key)
        state.awaiting_input = False
        result.state = state
        result.collected_fields = dict(state.collected_fields)
        result.finished = True
        result.dead_end = True
        return result

    async def _execute_node(self, node: ScenarioNode) -> NodeExecution | None:
        """Нода модуля: хук исполнения или `None` — тогда работает обычный текст."""
        if node.type == MESSAGE_NODE_TYPE:
            return None
        if self._node_executors is not None:
            executor = self._node_executors.get(node.type)
        else:
            definition = scenario_node_definition(node.type)
            executor = definition.execute if definition is not None else None
        if executor is None:
            return None
        try:
            return await executor(self._node_context, node)
        except AppError:
            raise
        except Exception:
            logger.warning("Нода «%s» модуля упала: показываем текст ноды", node.type)
            return None

    @staticmethod
    def _message_output(node: ScenarioNode) -> NodeOutput:
        return NodeOutput(
            node_id=node.id,
            text=node.text,
            buttons=tuple((button.id, button.label) for button in node.buttons),
            action=node.action.kind,
        )

    async def _next_edge(
        self,
        graph: ScenarioGraph,
        node: ScenarioNode,
        *,
        text: str,
        button_id: str | None,
        intent_matcher: IntentMatcher | None,
    ) -> ScenarioEdge | None:
        edges = [
            edge
            for edge in graph.edges
            if edge.source == node.id and edge.mode is EdgeMode.AWAIT_INPUT
        ]
        if button_id is not None:
            for edge in edges:
                if edge.condition is not None and edge.condition.button_id == button_id:
                    return edge
            return None

        normalized = text.casefold()
        for edge in edges:
            pressed = edge.condition.button_id if edge.condition else None
            if pressed is None:
                continue
            label = next((button.label for button in node.buttons if button.id == pressed), None)
            if label is not None and label.strip().casefold() == normalized:
                return edge

        intent_edges = [
            edge
            for edge in edges
            if edge.condition is not None and edge.condition.intent and not edge.condition.button_id
        ]
        if intent_edges:
            if len(intent_edges) == 1:
                return intent_edges[0]
            if intent_matcher is not None and text:
                options = [
                    edge.condition.intent
                    for edge in intent_edges
                    if edge.condition is not None and edge.condition.intent
                ]
                chosen = await intent_matcher(text, options)
                for edge in intent_edges:
                    if edge.condition is not None and edge.condition.intent == chosen:
                        return edge

        default_edges = [
            edge
            for edge in edges
            if edge.condition is None
            or (edge.condition.button_id is None and not edge.condition.intent)
        ]
        if len(default_edges) == 1:
            return default_edges[0]
        return None

    @staticmethod
    def _node(graph: ScenarioGraph, node_id: str | None) -> ScenarioNode | None:
        if node_id is None:
            return None
        return next((node for node in graph.nodes if node.id == node_id), None)

    @staticmethod
    def _edge(graph: ScenarioGraph, node: ScenarioNode, mode: EdgeMode) -> ScenarioEdge | None:
        return next(
            (edge for edge in graph.edges if edge.source == node.id and edge.mode is mode),
            None,
        )

    @staticmethod
    def _has_await_edges(graph: ScenarioGraph, node: ScenarioNode) -> bool:
        return any(
            edge.source == node.id and edge.mode is EdgeMode.AWAIT_INPUT for edge in graph.edges
        )
