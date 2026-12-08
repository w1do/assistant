"""Сценарии в pipeline Telegram: маршрутизация, кнопки, заявка, fallback и сброс."""

import json
from uuid import UUID

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import get_settings
from app.core.errors import LLMProviderError
from app.modules.assistants.models import Assistant
from app.modules.billing.models import BalanceTransaction
from app.modules.chat.models import Message, RequestLog
from app.modules.chat.prompts import NEUTRAL_NO_BALANCE
from app.modules.scenarios.models import (
    IntentLog,
    Scenario,
    ScenarioActivation,
    ScenarioDialogState,
    ScenarioVersion,
)
from app.modules.scenarios.state import DialogKey
from app.modules.workspaces.models import Workspace
from app.shared.enums import Channel, MessageRole, RequestStatus, ScenarioStatus
from app.shared.llm.base import ChatResult
from tests.conftest import (
    VALID_BOT_TOKEN,
    create_assistant,
    create_workspace,
    top_up_balance,
)

SECRET_HEADER = "X-Telegram-Bot-Api-Secret-Token"
CHAT_ID = 777
ADMIN_ID = 333


@pytest.fixture(autouse=True)
def scenario_env(monkeypatch) -> None:
    monkeypatch.setenv("TELEGRAM_WEBHOOK_BASE_URL", "https://panel.test")
    monkeypatch.setenv("OPENCODE_GO_BASE_URL", "https://llm.test/v1")
    monkeypatch.setenv("OPENCODE_GO_API_KEY", "global-key")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


class RoutingChat:
    """Один LLM на два дела: классификатор сценариев и обычный RAG-ответ."""

    def __init__(self) -> None:
        self.classifier_answers: dict[str, str] = {}
        self.default_classifier_answer = '{"scenario_id": null, "confidence": 0.0}'
        self.classifier_error: Exception | None = None
        self.rag_answer = "Ответ по базе знаний."
        self.classifier_calls = 0
        self.rag_calls = 0

    async def chat(self, messages: list[dict[str, str]], *, model: str) -> str:
        system = messages[0]["content"]
        if '"scenario_id"' in system:
            self.classifier_calls += 1
            if self.classifier_error is not None:
                raise self.classifier_error
            return self.classifier_answers.get(
                messages[-1]["content"], self.default_classifier_answer
            )
        self.rag_calls += 1
        return self.rag_answer

    async def chat_with_tools(
        self, messages: list[dict[str, str]], *, model: str, tools: list[dict]
    ) -> ChatResult:
        self.rag_calls += 1
        return ChatResult(content=self.rag_answer)


@pytest.fixture
def routing_chat(worker_deps) -> RoutingChat:
    fake = RoutingChat()
    worker_deps.chat_client_factory = lambda credentials: fake
    return fake


def make_update(update_id: int, *, text: str) -> dict:
    return {
        "update_id": update_id,
        "message": {
            "message_id": update_id,
            "from": {
                "id": CHAT_ID,
                "is_bot": False,
                "username": "client",
                "first_name": "Иван",
                "language_code": "ru",
            },
            "chat": {"id": CHAT_ID, "type": "private"},
            "date": 1,
            "text": text,
        },
    }


def make_callback(update_id: int, data: str) -> dict:
    return {
        "update_id": update_id,
        "callback_query": {
            "id": f"callback-{update_id}",
            "from": {"id": CHAT_ID, "is_bot": False, "username": "client"},
            "message": {"chat": {"id": CHAT_ID, "type": "private"}},
            "data": data,
        },
    }


def node(node_id: str, text: str, *, buttons=None, action: str = "none") -> dict:
    return {
        "id": node_id,
        "type": "message",
        "text": text,
        "buttons": buttons or [],
        "action": {"kind": action},
        "position": {"x": 0, "y": 0},
    }


def edge(edge_id: str, source: str, target: str, button_id: str) -> dict:
    return {
        "id": edge_id,
        "source": source,
        "target": target,
        "mode": "await_input",
        "condition": {"button_id": button_id},
    }


def greeting_graph() -> dict:
    return {
        "nodes": [
            node(
                "start",
                "Здравствуйте! Чем помочь?",
                buttons=[
                    {"id": "price", "label": "Цена"},
                    {"id": "human", "label": "Оператор"},
                ],
            ),
            node("price", "Оставьте контакт, и мы перезвоним.", action="collect_lead"),
            node("human", "Передаю диалог оператору.", action="handoff"),
        ],
        "edges": [
            edge("e-price", "start", "price", "price"),
            edge("e-human", "start", "human", "human"),
        ],
        "meta": {"schema_version": "1", "start_node_id": "start"},
    }


def fallback_graph() -> dict:
    return {
        "nodes": [
            node("start", "Здравствуйте! Чем помочь?"),
            node("fallback", "Не понял вопрос, уточните, пожалуйста."),
        ],
        "edges": [],
        "meta": {
            "schema_version": "1",
            "start_node_id": "start",
            "fallback_node_id": "fallback",
        },
    }


async def setup_assistant(client: AsyncClient, superadmin: dict, session_factory) -> tuple:
    workspace = await create_workspace(client, superadmin["token"], "Сценарии Telegram")
    assistant = await create_assistant(
        client,
        superadmin["token"],
        workspace["id"],
        bot_token=VALID_BOT_TOKEN,
        admin_ids=[ADMIN_ID],
    )
    async with session_factory() as session:
        stored = await session.get(Assistant, UUID(assistant["id"]))
        secret = stored.webhook_secret
    return workspace, assistant, secret


async def add_scenario(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    workspace: dict,
    assistant: dict,
    graph: dict,
    name: str = "Приветствие",
    status: ScenarioStatus = ScenarioStatus.PUBLISHED,
    is_enabled: bool = True,
    position: int = 0,
    triggers: list[str] | None = None,
) -> UUID:
    async with session_factory() as session:
        scenario = Scenario(
            workspace_id=UUID(workspace["id"]),
            name=name,
            status=status,
            current_version=1,
            triggers=triggers or [],
        )
        session.add(scenario)
        await session.flush()
        session.add(
            ScenarioVersion(
                scenario_id=scenario.id,
                workspace_id=UUID(workspace["id"]),
                version_number=1,
                graph=graph,
            )
        )
        session.add(
            ScenarioActivation(
                workspace_id=UUID(workspace["id"]),
                assistant_id=UUID(assistant["id"]),
                scenario_id=scenario.id,
                position=position,
                is_enabled=is_enabled,
            )
        )
        await session.commit()
        return scenario.id


async def post_update(client: AsyncClient, assistant_id: str, secret: str, update: dict):
    return await client.post(
        f"/api/v1/telegram/webhook/{assistant_id}",
        json=update,
        headers={SECRET_HEADER: secret},
    )


def send_message_payloads(telegram, chat_id: int) -> list[dict]:
    return [
        payload
        for method, payload in telegram.calls
        if method == "sendMessage" and payload.get("chat_id") == chat_id
    ]


async def test_scenario_answers_instead_of_rag(
    client: AsyncClient,
    superadmin: dict,
    session_factory,
    telegram,
    routing_chat: RoutingChat,
) -> None:
    workspace, assistant, secret = await setup_assistant(client, superadmin, session_factory)
    scenario_id = await add_scenario(
        session_factory, workspace=workspace, assistant=assistant, graph=greeting_graph()
    )
    routing_chat.classifier_answers = {
        "Привет": json.dumps({"scenario_id": str(scenario_id), "confidence": 0.9})
    }

    await post_update(client, assistant["id"], secret, make_update(1, text="Привет"))

    assert telegram.messages_to(CHAT_ID) == ["Здравствуйте! Чем помочь?"]
    [payload] = send_message_payloads(telegram, CHAT_ID)
    assert payload["reply_markup"]["inline_keyboard"] == [
        [{"text": "Цена", "callback_data": "scn:price"}],
        [{"text": "Оператор", "callback_data": "scn:human"}],
    ]
    assert routing_chat.rag_calls == 0
    assert routing_chat.classifier_calls == 1

    async with session_factory() as session:
        intent = await session.scalar(
            select(IntentLog).where(IntentLog.assistant_id == UUID(assistant["id"]))
        )
        answer = await session.scalar(select(Message).where(Message.role == MessageRole.ASSISTANT))
    assert intent is not None
    assert intent.intent == "Приветствие"
    assert intent.confidence == 0.9
    assert intent.scenario_id == scenario_id
    assert intent.chat_id == CHAT_ID
    assert answer is not None and answer.content == "Здравствуйте! Чем помочь?"


async def test_without_activations_behaviour_is_unchanged(
    client: AsyncClient,
    superadmin: dict,
    session_factory,
    telegram,
    routing_chat: RoutingChat,
) -> None:
    workspace, assistant, secret = await setup_assistant(client, superadmin, session_factory)
    await add_scenario(
        session_factory,
        workspace=workspace,
        assistant=assistant,
        graph=greeting_graph(),
        status=ScenarioStatus.DRAFT,
        is_enabled=False,
    )

    await post_update(client, assistant["id"], secret, make_update(1, text="Сколько стоит?"))

    assert telegram.messages_to(CHAT_ID) == [routing_chat.rag_answer]
    assert routing_chat.rag_calls == 1
    assert routing_chat.classifier_calls == 0


async def test_draft_scenario_is_ignored(
    client: AsyncClient,
    superadmin: dict,
    session_factory,
    telegram,
    routing_chat: RoutingChat,
) -> None:
    workspace, assistant, secret = await setup_assistant(client, superadmin, session_factory)
    draft_id = await add_scenario(
        session_factory,
        workspace=workspace,
        assistant=assistant,
        graph=greeting_graph(),
        status=ScenarioStatus.DRAFT,
    )
    routing_chat.classifier_answers = {
        "Привет": json.dumps({"scenario_id": str(draft_id), "confidence": 0.95})
    }

    await post_update(client, assistant["id"], secret, make_update(1, text="Привет"))

    assert telegram.messages_to(CHAT_ID) == [routing_chat.rag_answer]
    assert routing_chat.classifier_calls == 0


async def test_classifier_failure_falls_back_to_rag(
    client: AsyncClient,
    superadmin: dict,
    session_factory,
    telegram,
    routing_chat: RoutingChat,
) -> None:
    workspace, assistant, secret = await setup_assistant(client, superadmin, session_factory)
    await add_scenario(
        session_factory, workspace=workspace, assistant=assistant, graph=greeting_graph()
    )
    routing_chat.classifier_error = LLMProviderError("provider down")

    await post_update(client, assistant["id"], secret, make_update(1, text="Привет"))

    assert telegram.messages_to(CHAT_ID) == [routing_chat.rag_answer]
    assert routing_chat.rag_calls == 1
    async with session_factory() as session:
        intent = await session.scalar(
            select(IntentLog).where(IntentLog.assistant_id == UUID(assistant["id"]))
        )
    assert intent is not None and intent.intent == "unavailable"


async def test_fallback_node_runs_before_rag(
    client: AsyncClient,
    superadmin: dict,
    session_factory,
    telegram,
    routing_chat: RoutingChat,
) -> None:
    workspace, assistant, secret = await setup_assistant(client, superadmin, session_factory)
    await add_scenario(
        session_factory, workspace=workspace, assistant=assistant, graph=fallback_graph()
    )

    await post_update(client, assistant["id"], secret, make_update(1, text="Какая погода?"))

    assert telegram.messages_to(CHAT_ID) == ["Не понял вопрос, уточните, пожалуйста."]
    assert routing_chat.rag_calls == 0
    async with session_factory() as session:
        intent = await session.scalar(
            select(IntentLog).where(IntentLog.assistant_id == UUID(assistant["id"]))
        )
    assert intent is not None and intent.intent == "fallback"


async def test_button_collects_lead_and_notifies_admins(
    client: AsyncClient,
    superadmin: dict,
    session_factory,
    telegram,
    routing_chat: RoutingChat,
) -> None:
    workspace, assistant, secret = await setup_assistant(client, superadmin, session_factory)
    scenario_id = await add_scenario(
        session_factory, workspace=workspace, assistant=assistant, graph=greeting_graph()
    )
    routing_chat.classifier_answers = {
        "Привет": json.dumps({"scenario_id": str(scenario_id), "confidence": 0.9})
    }
    await post_update(client, assistant["id"], secret, make_update(1, text="Привет"))

    await post_update(client, assistant["id"], secret, make_callback(2, "scn:price"))

    assert telegram.messages_to(CHAT_ID)[-1] == "Оставьте контакт, и мы перезвоним."

    await post_update(
        client,
        assistant["id"],
        secret,
        make_update(3, text="Иван, +7 999 000-00-00"),
    )

    # Собранная заявка теперь ядровая: администратору уходит карточка с кнопками решения.
    admin_message = telegram.messages_to(ADMIN_ID)[-1]
    assert "Новая заявка" in admin_message
    assert "+7 999 000-00-00" in admin_message
    async with session_factory() as session:
        snapshot = await session.scalar(
            select(ScenarioDialogState).where(
                ScenarioDialogState.assistant_id == UUID(assistant["id"])
            )
        )
    assert snapshot is not None
    assert snapshot.collected_fields == {"price": "Иван, +7 999 000-00-00"}
    assert routing_chat.rag_calls == 0


async def test_button_handoff_notifies_admins(
    client: AsyncClient,
    superadmin: dict,
    session_factory,
    telegram,
    routing_chat: RoutingChat,
) -> None:
    workspace, assistant, secret = await setup_assistant(client, superadmin, session_factory)
    scenario_id = await add_scenario(
        session_factory, workspace=workspace, assistant=assistant, graph=greeting_graph()
    )
    routing_chat.classifier_answers = {
        "Привет": json.dumps({"scenario_id": str(scenario_id), "confidence": 0.9})
    }
    await post_update(client, assistant["id"], secret, make_update(1, text="Привет"))

    await post_update(client, assistant["id"], secret, make_callback(2, "scn:human"))

    assert telegram.messages_to(CHAT_ID)[-1] == "Передаю диалог оператору."
    admin_message = telegram.messages_to(ADMIN_ID)[-1]
    assert "сценарий передал диалог оператору" in admin_message


async def test_expired_state_falls_back_to_knowledge_base(
    client: AsyncClient,
    superadmin: dict,
    session_factory,
    telegram,
    routing_chat: RoutingChat,
    cache,
) -> None:
    workspace, assistant, secret = await setup_assistant(client, superadmin, session_factory)
    scenario_id = await add_scenario(
        session_factory, workspace=workspace, assistant=assistant, graph=greeting_graph()
    )
    routing_chat.classifier_answers = {
        "Привет": json.dumps({"scenario_id": str(scenario_id), "confidence": 0.9})
    }
    await post_update(client, assistant["id"], secret, make_update(1, text="Привет"))

    # Имитация истечения TTL ожидания ввода: состояние в Redis пропало.
    await cache.delete(
        DialogKey(
            assistant_id=UUID(assistant["id"]),
            channel=Channel.TELEGRAM,
            external_user_id=str(CHAT_ID),
        ).redis_key
    )
    routing_chat.classifier_answers = {}
    await post_update(client, assistant["id"], secret, make_update(2, text="А сколько стоит?"))

    assert telegram.messages_to(CHAT_ID)[-1] == routing_chat.rag_answer
    assert routing_chat.rag_calls == 1


async def test_trigger_starts_scenario_without_classifier(
    client: AsyncClient,
    superadmin: dict,
    session_factory,
    telegram,
    routing_chat: RoutingChat,
) -> None:
    workspace, assistant, secret = await setup_assistant(client, superadmin, session_factory)
    scenario_id = await add_scenario(
        session_factory,
        workspace=workspace,
        assistant=assistant,
        graph=greeting_graph(),
        triggers=["привет", "здравствуйте"],
    )

    await post_update(client, assistant["id"], secret, make_update(1, text="Привет!"))

    assert telegram.messages_to(CHAT_ID) == ["Здравствуйте! Чем помочь?"]
    assert routing_chat.classifier_calls == 0
    assert routing_chat.rag_calls == 0
    async with session_factory() as session:
        intent = await session.scalar(
            select(IntentLog).where(IntentLog.assistant_id == UUID(assistant["id"]))
        )
    assert intent is not None
    assert intent.intent == "trigger:привет"
    assert intent.confidence == 1.0
    assert intent.scenario_id == scenario_id


async def test_trigger_priority_wins_over_weight(
    client: AsyncClient,
    superadmin: dict,
    session_factory,
    telegram,
    routing_chat: RoutingChat,
) -> None:
    workspace, assistant, secret = await setup_assistant(client, superadmin, session_factory)
    await add_scenario(
        session_factory,
        workspace=workspace,
        assistant=assistant,
        graph=greeting_graph(),
        name="Скидка",
        triggers=["скидка"],
        position=1,
    )
    preferred_id = await add_scenario(
        session_factory,
        workspace=workspace,
        assistant=assistant,
        graph=greeting_graph(),
        name="Приветствие",
        triggers=["скидк"],
        position=0,
    )

    await post_update(client, assistant["id"], secret, make_update(1, text="Есть скидка?"))

    assert routing_chat.classifier_calls == 0
    async with session_factory() as session:
        intent = await session.scalar(
            select(IntentLog).where(IntentLog.assistant_id == UUID(assistant["id"]))
        )
    assert intent is not None
    assert intent.scenario_id == preferred_id
    assert intent.intent == "trigger:скидк"
    assert intent.confidence == 0.7


async def test_trigger_miss_falls_back_to_classifier(
    client: AsyncClient,
    superadmin: dict,
    session_factory,
    telegram,
    routing_chat: RoutingChat,
) -> None:
    workspace, assistant, secret = await setup_assistant(client, superadmin, session_factory)
    scenario_id = await add_scenario(
        session_factory,
        workspace=workspace,
        assistant=assistant,
        graph=greeting_graph(),
        triggers=["цены", "оплата"],
    )
    routing_chat.classifier_answers = {
        "Привет": json.dumps({"scenario_id": str(scenario_id), "confidence": 0.9})
    }

    await post_update(client, assistant["id"], secret, make_update(1, text="Привет"))

    assert routing_chat.classifier_calls == 1
    async with session_factory() as session:
        intent = await session.scalar(
            select(IntentLog).where(IntentLog.assistant_id == UUID(assistant["id"]))
        )
    assert intent is not None
    assert intent.intent == "Приветствие"
    assert intent.confidence == 0.9


async def test_draft_triggers_are_ignored(
    client: AsyncClient,
    superadmin: dict,
    session_factory,
    telegram,
    routing_chat: RoutingChat,
) -> None:
    workspace, assistant, secret = await setup_assistant(client, superadmin, session_factory)
    await add_scenario(
        session_factory,
        workspace=workspace,
        assistant=assistant,
        graph=greeting_graph(),
        status=ScenarioStatus.DRAFT,
        triggers=["привет"],
    )

    await post_update(client, assistant["id"], secret, make_update(1, text="Привет!"))

    assert telegram.messages_to(CHAT_ID) == [routing_chat.rag_answer]
    assert routing_chat.classifier_calls == 0
    assert routing_chat.rag_calls == 1


async def test_scenario_without_triggers_still_uses_classifier(
    client: AsyncClient,
    superadmin: dict,
    session_factory,
    telegram,
    routing_chat: RoutingChat,
) -> None:
    workspace, assistant, secret = await setup_assistant(client, superadmin, session_factory)
    scenario_id = await add_scenario(
        session_factory, workspace=workspace, assistant=assistant, graph=greeting_graph()
    )
    routing_chat.classifier_answers = {
        "Привет": json.dumps({"scenario_id": str(scenario_id), "confidence": 0.9})
    }

    await post_update(client, assistant["id"], secret, make_update(1, text="Привет"))

    assert telegram.messages_to(CHAT_ID) == ["Здравствуйте! Чем помочь?"]
    assert routing_chat.classifier_calls == 1


async def callback_logs(session_factory) -> list[RequestLog]:
    async with session_factory() as session:
        logs = list((await session.scalars(select(RequestLog))).all())
    return [log for log in logs if log.question.startswith("кнопка")]


async def test_button_callback_writes_request_log_and_charges(
    client: AsyncClient,
    superadmin: dict,
    session_factory,
    telegram,
    routing_chat: RoutingChat,
    billing_enforced,
) -> None:
    """Нажатие кнопки идёт через журнал запросов и списание, как обычный ответ."""
    workspace, assistant, secret = await setup_assistant(client, superadmin, session_factory)
    scenario_id = await add_scenario(
        session_factory, workspace=workspace, assistant=assistant, graph=greeting_graph()
    )
    routing_chat.classifier_answers = {
        "Привет": json.dumps({"scenario_id": str(scenario_id), "confidence": 0.9})
    }
    await top_up_balance(client, superadmin["token"], workspace["id"], amount_minor=1000)

    await post_update(client, assistant["id"], secret, make_update(1, text="Привет"))
    await post_update(client, assistant["id"], secret, make_callback(2, "scn:price"))

    assert telegram.messages_to(CHAT_ID)[-1] == "Оставьте контакт, и мы перезвоним."
    [log] = await callback_logs(session_factory)
    assert log.channel == Channel.TELEGRAM
    assert log.status == RequestStatus.SUCCEEDED
    assert log.charged_minor == 10
    assert log.price_minor == 10
    assert log.answer == "Оставьте контакт, и мы перезвоним."
    assert log.duration_ms is not None
    async with session_factory() as session:
        charge = await session.scalar(
            select(BalanceTransaction).where(BalanceTransaction.request_log_id == log.id)
        )
        stored = await session.get(Workspace, UUID(workspace["id"]))
    assert charge is not None and charge.amount_minor == -10
    assert stored is not None and stored.balance_minor == 980


async def test_button_callback_without_balance_is_refused(
    client: AsyncClient,
    superadmin: dict,
    session_factory,
    telegram,
    routing_chat: RoutingChat,
    billing_enforced,
) -> None:
    """При нулевом балансе сценарий не двигается: отказ, журнала и списания нет."""
    workspace, assistant, secret = await setup_assistant(client, superadmin, session_factory)
    scenario_id = await add_scenario(
        session_factory, workspace=workspace, assistant=assistant, graph=greeting_graph()
    )
    routing_chat.classifier_answers = {
        "Привет": json.dumps({"scenario_id": str(scenario_id), "confidence": 0.9})
    }
    await top_up_balance(client, superadmin["token"], workspace["id"], amount_minor=1000)
    await post_update(client, assistant["id"], secret, make_update(1, text="Привет"))
    async with session_factory() as session:
        stored = await session.get(Workspace, UUID(workspace["id"]))
        assert stored is not None
        stored.balance_minor = 0
        await session.commit()

    await post_update(client, assistant["id"], secret, make_callback(2, "scn:price"))

    assert telegram.messages_to(CHAT_ID)[-1] == NEUTRAL_NO_BALANCE
    assert await callback_logs(session_factory) == []
