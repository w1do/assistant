"""Сценарии вызывают чат-эндпоинт с chat_model, а не с моделью тегирования."""

import json
from uuid import uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import get_settings
from app.modules.assistants.models import Assistant
from app.modules.scenarios import runtime
from app.modules.scenarios.classifier import ScenarioCandidate
from app.modules.scenarios.schemas import ScenarioGraph
from app.modules.workspaces.models import Workspace
from app.shared.enums import AssistantLanguage, AssistantTone, Channel
from tests.conftest import FakeCache, FakeChat


@pytest.fixture(autouse=True)
def llm_env(monkeypatch) -> None:
    monkeypatch.setenv("OPENCODE_GO_BASE_URL", "https://llm.test/v1")
    monkeypatch.setenv("OPENCODE_GO_API_KEY", "global-key")
    monkeypatch.setenv("LLM_CHAT_MODEL", "chat-model")
    monkeypatch.setenv("LLM_TAGGING_MODEL", "tag-model")
    monkeypatch.setenv("LLM_CHAT_BASE_URL", "")
    monkeypatch.setenv("LLM_CHAT_API_KEY", "")
    get_settings.cache_clear()
    yield


def _candidate() -> ScenarioCandidate:
    graph = ScenarioGraph.model_validate(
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
    return ScenarioCandidate(scenario_id=uuid4(), name="Сценарий", position=0, graph=graph)


async def test_classify_and_edge_matcher_use_chat_model(
    session_factory: async_sessionmaker[AsyncSession], chat: FakeChat
) -> None:
    async with session_factory() as session:
        workspace = Workspace(name="Сценарии", slug=f"ws-{uuid4().hex[:8]}", owner_id=uuid4())
        session.add(workspace)
        await session.flush()
        assistant = Assistant(
            workspace_id=workspace.id,
            name="Помощник",
            system_prompt="",
            tone=AssistantTone.NEUTRAL,
            language=AssistantLanguage.AUTO,
            strict_mode=False,
            blocked_topics=[],
        )
        session.add(assistant)
        await session.commit()

    candidate = _candidate()
    chat.answer = json.dumps({"scenario_id": str(candidate.scenario_id), "confidence": 0.9})
    ctx = runtime.ScenarioContext(
        session=session,
        assistant=assistant,
        workspace=workspace,
        channel=Channel.TELEGRAM,
        external_user_id="user",
        cache=FakeCache(),
        chat_factory=lambda credentials: chat,
        settings=get_settings(),
    )

    decision = await runtime._classify(ctx, [candidate], "Привет")
    assert decision is not None
    assert chat.models == ["chat-model"]

    matcher = runtime._edge_matcher(ctx)
    assert matcher is not None
    assert matcher._model == "chat-model"
