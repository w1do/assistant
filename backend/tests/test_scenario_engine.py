"""Движок сценария: старт, кнопки, «продолжить сразу», тупики, сбор заявки и TTL."""

from uuid import uuid4

from app.modules.scenarios.engine import ScenarioEngine
from app.modules.scenarios.schemas import AWAIT_INPUT_TTL_MINUTES, ScenarioGraph
from app.modules.scenarios.state import (
    STATE_TTL_SECONDS,
    DialogKey,
    DialogState,
    MemoryDialogStateStore,
)
from app.shared.enums import Channel


def node(
    node_id: str,
    text: str,
    *,
    buttons: list[dict] | None = None,
    action: str = "none",
) -> dict:
    return {
        "id": node_id,
        "type": "message",
        "text": text,
        "buttons": buttons or [],
        "action": {"kind": action},
        "position": {"x": 0, "y": 0},
    }


def edge(
    edge_id: str,
    source: str,
    target: str,
    *,
    mode: str = "await_input",
    button_id: str | None = None,
    intent: str | None = None,
) -> dict:
    condition = None
    if button_id is not None or intent is not None:
        condition = {}
        if button_id is not None:
            condition["button_id"] = button_id
        if intent is not None:
            condition["intent"] = intent
    return {
        "id": edge_id,
        "source": source,
        "target": target,
        "mode": mode,
        "condition": condition,
    }


def build_graph(
    nodes: list[dict],
    edges: list[dict],
    *,
    start: str = "start",
    fallback: str | None = None,
) -> ScenarioGraph:
    meta: dict = {"schema_version": "1", "start_node_id": start}
    if fallback is not None:
        meta["fallback_node_id"] = fallback
    return ScenarioGraph.model_validate({"nodes": nodes, "edges": edges, "meta": meta})


def greeting_graph() -> ScenarioGraph:
    return build_graph(
        [
            node(
                "start",
                "Здравствуйте! Чем помочь?",
                buttons=[
                    {"id": "price", "label": "Цена"},
                    {"id": "human", "label": "Оператор"},
                ],
            ),
            node("price", "Цена — 1000 ₽.", action="collect_lead"),
            node("human", "Передаю оператору.", action="handoff"),
        ],
        [
            edge("e-price", "start", "price", button_id="price"),
            edge("e-human", "start", "human", button_id="human"),
        ],
    )


async def start_engine(
    graph: ScenarioGraph, *, store: MemoryDialogStateStore | None = None
) -> tuple[ScenarioEngine, DialogKey, MemoryDialogStateStore]:
    store = store or MemoryDialogStateStore()
    engine = ScenarioEngine(store)
    key = DialogKey(assistant_id=uuid4(), channel=Channel.TELEGRAM, external_user_id="42")
    return engine, key, store


async def test_start_renders_node_and_awaits_input() -> None:
    graph = greeting_graph()
    engine, key, store = await start_engine(graph)

    result = await engine.start(graph, scenario_id=uuid4(), key=key)

    assert [output.text for output in result.outputs] == ["Здравствуйте! Чем помочь?"]
    assert result.outputs[0].buttons == (("price", "Цена"), ("human", "Оператор"))
    assert result.state is not None and result.state.awaiting_input is True
    assert result.finished is False
    saved = await store.load(key)
    assert saved is not None and saved.node_id == "start"


async def test_button_click_moves_to_branch_node() -> None:
    graph = greeting_graph()
    engine, key, _ = await start_engine(graph)
    scenario_id = uuid4()
    await engine.start(graph, scenario_id=scenario_id, key=key)
    state = DialogState(scenario_id=scenario_id, node_id="start", awaiting_input=True)

    result = await engine.advance(graph, state=state, key=key, button_id="price")

    assert [output.text for output in result.outputs] == ["Цена — 1000 ₽."]
    assert result.outputs[0].action.value == "collect_lead"
    assert result.state is not None and result.state.awaiting_input is True


async def test_typed_button_label_is_matched_too() -> None:
    graph = greeting_graph()
    engine, key, _ = await start_engine(graph)
    scenario_id = uuid4()
    await engine.start(graph, scenario_id=scenario_id, key=key)
    state = DialogState(scenario_id=scenario_id, node_id="start", awaiting_input=True)

    result = await engine.advance(graph, state=state, key=key, text="  цена ")

    assert [output.text for output in result.outputs] == ["Цена — 1000 ₽."]


async def test_continue_edge_runs_without_waiting() -> None:
    graph = build_graph(
        [
            node("start", "Старт"),
            node("second", "Второй шаг"),
            node("third", "Третий шаг"),
        ],
        [
            edge("e1", "start", "second", mode="continue"),
            edge("e2", "second", "third"),
        ],
    )
    engine, key, store = await start_engine(graph)
    scenario_id = uuid4()

    result = await engine.start(graph, scenario_id=scenario_id, key=key)

    assert [output.text for output in result.outputs] == ["Старт", "Второй шаг"]
    assert result.state is not None and result.state.node_id == "second"
    assert (await store.load(key)).node_id == "second"

    advanced = await engine.advance(graph, state=result.state, key=key, text="дальше")
    assert [output.text for output in advanced.outputs] == ["Третий шаг"]
    assert advanced.finished is True
    assert await store.load(key) is None


async def test_unmatched_input_is_dead_end_and_resets_state() -> None:
    graph = greeting_graph()
    engine, key, store = await start_engine(graph)
    scenario_id = uuid4()
    await engine.start(graph, scenario_id=scenario_id, key=key)
    state = DialogState(scenario_id=scenario_id, node_id="start", awaiting_input=True)

    result = await engine.advance(graph, state=state, key=key, text="погода на завтра")

    assert result.outputs == []
    assert result.dead_end is True
    assert result.finished is True
    assert await store.load(key) is None


async def test_semantic_intent_edge_uses_matcher() -> None:
    graph = build_graph(
        [
            node("start", "Что вас интересует?"),
            node("price", "Цена — 1000 ₽."),
            node("delivery", "Доставка — 2 дня."),
        ],
        [
            edge("e-price", "start", "price", intent="цена"),
            edge("e-delivery", "start", "delivery", intent="доставка"),
        ],
    )
    engine, key, _ = await start_engine(graph)
    scenario_id = uuid4()
    await engine.start(graph, scenario_id=scenario_id, key=key)
    state = DialogState(scenario_id=scenario_id, node_id="start", awaiting_input=True)

    async def matcher(text: str, options) -> str | None:
        assert text == "сколько стоит?"
        assert list(options) == ["цена", "доставка"]
        return "цена"

    result = await engine.advance(
        graph, state=state, key=key, text="сколько стоит?", intent_matcher=matcher
    )

    assert [output.text for output in result.outputs] == ["Цена — 1000 ₽."]


async def test_collect_action_saves_input_and_finishes() -> None:
    graph = greeting_graph()
    engine, key, _ = await start_engine(graph)
    scenario_id = uuid4()
    await engine.start(graph, scenario_id=scenario_id, key=key)
    state = DialogState(scenario_id=scenario_id, node_id="price", awaiting_input=True)
    state.collected_fields = {}

    result = await engine.advance(graph, state=state, key=key, text="Иван, +7 999 000-00-00")

    assert result.collected == {"price": "Иван, +7 999 000-00-00"}
    assert result.collected_fields == result.collected
    assert result.finished is True
    assert result.outputs == []


async def test_collect_node_without_edges_still_waits_for_input() -> None:
    graph = build_graph(
        [node("contact", "Оставьте телефон", action="collect_contact")],
        [],
        start="contact",
    )
    engine, key, _ = await start_engine(graph)
    result = await engine.start(graph, scenario_id=uuid4(), key=key)

    assert result.state is not None and result.state.awaiting_input is True

    advanced = await engine.advance(graph, state=result.state, key=key, text="+7 999")
    assert advanced.collected == {"contact": "+7 999"}


async def test_state_ttl_expires_and_resets_dialog() -> None:
    now = [1000.0]
    store = MemoryDialogStateStore(ttl_seconds=STATE_TTL_SECONDS, clock=lambda: now[0])
    graph = greeting_graph()
    engine, key, _ = await start_engine(graph, store=store)
    await engine.start(graph, scenario_id=uuid4(), key=key)

    assert await store.load(key) is not None
    now[0] += STATE_TTL_SECONDS + 1
    assert await store.load(key) is None
    assert AWAIT_INPUT_TTL_MINUTES == 15


async def test_unknown_node_in_state_is_dead_end() -> None:
    graph = greeting_graph()
    engine, key, store = await start_engine(graph)
    await store.save(
        key,
        DialogState(scenario_id=uuid4(), node_id="ghost", awaiting_input=True),
    )
    state = await store.load(key)
    assert state is not None

    result = await engine.advance(graph, state=state, key=key, text="привет")

    assert result.dead_end is True
    assert await store.load(key) is None


async def test_fallback_start_ignores_scenario_start() -> None:
    graph = build_graph(
        [
            node("start", "Здравствуйте!"),
            node("fallback", "Не понял вопрос, уточните."),
        ],
        [],
        fallback="fallback",
    )
    engine, key, _ = await start_engine(graph)

    result = await engine.start(
        graph, scenario_id=uuid4(), key=key, node_id=graph.meta.fallback_node_id
    )

    assert [output.text for output in result.outputs] == ["Не понял вопрос, уточните."]
    assert result.finished is True
