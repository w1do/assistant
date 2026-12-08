"""Классификатор интентов: моки LLM, приоритет, кэш, таймаут и фильтр сценариев."""

import asyncio
import json
from uuid import uuid4

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.core.errors import LLMProviderError
from app.modules.assistants.models import Assistant
from app.modules.scenarios import repository
from app.modules.scenarios.classifier import (
    IntentClassifier,
    IntentMatch,
    ScenarioCandidate,
    SemanticEdgeMatcher,
    select_scenario,
)
from app.modules.scenarios.models import Scenario, ScenarioActivation, ScenarioVersion
from app.modules.scenarios.schemas import ScenarioGraph
from app.modules.users.repository import create_user
from app.modules.workspaces.models import Workspace
from app.shared.enums import ScenarioStatus
from app.shared.llm.base import ChatResult
from tests.conftest import FakeCache


class FakeClassifierChat:
    """LLM, который отвечает заранее заданным JSON или падает."""

    def __init__(
        self,
        answer: str = "{}",
        *,
        error: Exception | None = None,
        delay: float = 0.0,
    ) -> None:
        self.answer = answer
        self.error = error
        self.delay = delay
        self.calls: list[list[dict[str, str]]] = []

    async def chat(self, messages: list[dict[str, str]], *, model: str) -> str:
        self.calls.append(messages)
        if self.delay:
            await asyncio.sleep(self.delay)
        if self.error is not None:
            raise self.error
        return self.answer

    async def chat_with_tools(
        self, messages: list[dict[str, str]], *, model: str, tools: list[dict]
    ) -> ChatResult:
        return ChatResult(content=await self.chat(messages, model=model))


def make_settings(*, timeout: float = 0.05, min_confidence: float = 0.5) -> Settings:
    return Settings(
        scenario_intent_timeout_seconds=timeout,
        scenario_intent_min_confidence=min_confidence,
    )


def make_graph() -> ScenarioGraph:
    return ScenarioGraph.model_validate(
        {
            "nodes": [
                {
                    "id": "start",
                    "type": "message",
                    "text": "Здравствуйте!",
                    "buttons": [],
                    "action": {"kind": "none"},
                    "position": {"x": 0, "y": 0},
                }
            ],
            "edges": [],
            "meta": {"schema_version": "1", "start_node_id": "start"},
        }
    )


def make_candidate(name: str, position: int) -> ScenarioCandidate:
    return ScenarioCandidate(scenario_id=uuid4(), name=name, position=position, graph=make_graph())


def classifier(
    chat: FakeClassifierChat, cache: FakeCache, settings: Settings | None = None
) -> IntentClassifier:
    return IntentClassifier(
        chat=chat,
        model="classifier-model",
        cache=cache,
        settings=settings or make_settings(),
    )


async def test_single_match_is_selected(cache: FakeCache) -> None:
    greeting = make_candidate("Приветствие", position=0)
    chat = FakeClassifierChat(
        json.dumps({"scenario_id": str(greeting.scenario_id), "confidence": 0.88})
    )

    decision = await classifier(chat, cache).classify("Привет", [greeting], assistant_id=uuid4())

    assert decision.selected is not None
    assert decision.selected.scenario_id == greeting.scenario_id
    assert decision.confidence == 0.88
    assert decision.degraded is False


async def test_priority_wins_over_confidence(cache: FakeCache) -> None:
    high_priority = make_candidate("Приветствие", position=0)
    low_priority = make_candidate("Скидка", position=1)
    chat = FakeClassifierChat(
        json.dumps(
            {
                "scenario_id": [
                    str(low_priority.scenario_id),
                    str(high_priority.scenario_id),
                ],
                "confidence": 0.95,
            }
        )
    )

    decision = await classifier(chat, cache).classify(
        "Здравствуйте, есть скидка?", [high_priority, low_priority], assistant_id=uuid4()
    )

    assert decision.selected is not None
    assert decision.selected.scenario_id == high_priority.scenario_id


def test_confidence_is_tie_breaker_for_equal_priority() -> None:
    first = make_candidate("Первый", position=0)
    second = make_candidate("Второй", position=0)
    matches = (
        IntentMatch(scenario_id=first.scenario_id, confidence=0.4),
        IntentMatch(scenario_id=second.scenario_id, confidence=0.9),
    )

    selected = select_scenario([first, second], matches)

    assert selected is not None
    assert selected.scenario_id == second.scenario_id


async def test_low_confidence_is_not_a_match(cache: FakeCache) -> None:
    greeting = make_candidate("Приветствие", position=0)
    chat = FakeClassifierChat(
        json.dumps({"scenario_id": str(greeting.scenario_id), "confidence": 0.2})
    )

    decision = await classifier(chat, cache).classify("Привет", [greeting], assistant_id=uuid4())

    assert decision.selected is None
    assert decision.degraded is False


async def test_unknown_scenario_id_is_ignored(cache: FakeCache) -> None:
    greeting = make_candidate("Приветствие", position=0)
    chat = FakeClassifierChat(json.dumps({"scenario_id": str(uuid4()), "confidence": 0.9}))

    decision = await classifier(chat, cache).classify("Привет", [greeting], assistant_id=uuid4())

    assert decision.selected is None
    assert decision.degraded is False


async def test_timeout_degrades_without_exception(cache: FakeCache) -> None:
    greeting = make_candidate("Приветствие", position=0)
    chat = FakeClassifierChat(delay=0.2)
    settings = make_settings(timeout=0.01)

    decision = await classifier(chat, cache, settings).classify(
        "Привет", [greeting], assistant_id=uuid4()
    )

    assert decision.degraded is True
    assert decision.selected is None


async def test_provider_error_degrades(cache: FakeCache) -> None:
    greeting = make_candidate("Приветствие", position=0)
    chat = FakeClassifierChat(error=LLMProviderError("down"))

    decision = await classifier(chat, cache).classify("Привет", [greeting], assistant_id=uuid4())

    assert decision.degraded is True


async def test_broken_json_degrades(cache: FakeCache) -> None:
    greeting = make_candidate("Приветствие", position=0)
    chat = FakeClassifierChat("Не понял задачу, вот вам текст.")

    decision = await classifier(chat, cache).classify("Привет", [greeting], assistant_id=uuid4())

    assert decision.degraded is True


async def test_cache_skips_second_llm_call(cache: FakeCache) -> None:
    greeting = make_candidate("Приветствие", position=0)
    chat = FakeClassifierChat(
        json.dumps({"scenario_id": str(greeting.scenario_id), "confidence": 0.9})
    )
    engine = classifier(chat, cache)
    assistant_id = uuid4()

    first = await engine.classify("Привет", [greeting], assistant_id=assistant_id)
    second = await engine.classify("Привет", [greeting], assistant_id=assistant_id)

    assert len(chat.calls) == 1
    assert first.selected is not None and second.selected is not None
    assert second.from_cache is True


async def test_semantic_edge_matcher_returns_known_option(cache: FakeCache) -> None:
    chat = FakeClassifierChat(json.dumps({"intent": "доставка"}))
    matcher = SemanticEdgeMatcher(chat=chat, model="classifier-model", settings=make_settings())

    chosen = await matcher("Когда привезёте?", ["цена", "доставка"])

    assert chosen == "доставка"
    assert await matcher("Когда привезёте?", ["цена"]) is None


async def test_router_drops_drafts_and_disabled_scenarios(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async with session_factory() as session:
        user = await create_user(
            session, email="routing@example.com", password_hash="hash", full_name="Routing"
        )
        workspace = Workspace(name="Маршрутизация", slug="routing", owner_id=user.id)
        session.add(workspace)
        await session.flush()
        assistant = Assistant(workspace_id=workspace.id, name="Бот")
        session.add(assistant)
        await session.flush()
        published = await _scenario(
            session, workspace, assistant, "Приветствие", ScenarioStatus.PUBLISHED, 0
        )
        await _scenario(session, workspace, assistant, "Черновик", ScenarioStatus.DRAFT, 1)
        await _scenario(
            session,
            workspace,
            assistant,
            "Выключенный",
            ScenarioStatus.PUBLISHED,
            2,
            is_enabled=False,
        )
        await session.commit()

        rows = await repository.list_active_scenarios(
            session, workspace_id=workspace.id, assistant_id=assistant.id
        )

    assert [scenario.id for _, scenario, _ in rows] == [published.id]


async def _scenario(
    session: AsyncSession,
    workspace: Workspace,
    assistant: Assistant,
    name: str,
    status: ScenarioStatus,
    position: int,
    *,
    is_enabled: bool = True,
) -> Scenario:
    scenario = Scenario(workspace_id=workspace.id, name=name, status=status, current_version=1)
    session.add(scenario)
    await session.flush()
    session.add(
        ScenarioVersion(
            scenario_id=scenario.id,
            workspace_id=workspace.id,
            version_number=1,
            graph=make_graph().model_dump(mode="json"),
        )
    )
    session.add(
        ScenarioActivation(
            workspace_id=workspace.id,
            assistant_id=assistant.id,
            scenario_id=scenario.id,
            position=position,
            is_enabled=is_enabled,
        )
    )
    await session.flush()
    return scenario
