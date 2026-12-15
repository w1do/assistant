"""Инструменты модулей в пайплайне: диалог, вызовы, результат модели и лимит шагов.

Демо-модуль объявляет инструмент `demo_offer`: он запоминает контекст вызова и
возвращает время со служебным идентификатором. По этом сценарию видно, что ядро не
знает имён модулей: оно собирает инструменты из реестра по включённому модулю,
передаёт вызов по имени функции и возвращает модели результат сообщением роли `tool`.
"""

import json
import sys
from pathlib import Path
from typing import Any

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import get_settings
from app.core.modules import runtime as module_runtime
from app.core.modules.manifest import ModuleManifest
from app.core.modules.registry import ModuleRegistry, module_store
from app.modules.assistants.models import Assistant
from app.modules.chat import pipeline as chat_pipeline
from app.modules.chat.booking_guard import HONEST_RETRY_REPLY
from app.modules.chat.escalation import TOOL_FAILURE_REASON
from app.modules.chat.pipeline import TOOL_MAX_STEPS, ChatAnswer, ChatPipeline
from app.modules.workspaces.models import Workspace
from app.shared.llm.base import ToolCall
from app.shared.llm.client import OpenCodeGoClient
from tests.conftest import FakeChat, FakeEmbedder, FakeVectorStore
from tests.modules_support import (  # noqa: F401 - фикстуры импортируются в тест
    assistant_module_row,
    install_module_row,
    make_account_rows,
    modules_db_fixture,
    modules_env_fixture,
)

TOOL_NAME = "demo_offer"
TOOL_REPLY = "Демо: свободное время — завтра в 10:00."

# Модуль с типизированной ошибкой: занятый слот — ответ модуля, а не сбой вызова.
BUSY_MODULE_KEY = "busymod"
BUSY_TOOL_NAME = "busy_hold"


@pytest.fixture(autouse=True)
def llm_env(monkeypatch) -> None:
    monkeypatch.setenv("OPENCODE_GO_BASE_URL", "https://llm.test/v1")
    monkeypatch.setenv("OPENCODE_GO_API_KEY", "global-key")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def demo_module() -> Any:
    return sys.modules["ext_modules.demo"]


async def ask(
    session_factory: async_sessionmaker[AsyncSession],
    workspace_id,
    assistant_id,
    chat: FakeChat,
    *,
    question: str = "Хочу записаться на ботокс",
) -> ChatAnswer:
    """Один вопрос через пайплайн с сессией: как тест-чат панели, с коммитом после ответа."""
    async with session_factory() as session:
        assistant = await session.get(Assistant, assistant_id)
        workspace = await session.get(Workspace, workspace_id)
        pipeline = ChatPipeline(
            settings=get_settings(),
            embedder_factory=lambda key: FakeEmbedder(),
            chat_factory=lambda credentials: chat,
            vector_store=FakeVectorStore(),
            session=session,
        )
        answer = await pipeline.answer(
            assistant=assistant,
            workspace=workspace,
            question=question,
            external_user_id="777",
        )
        # Журнал страховки пишется в той же сессии: коммитим, как маршрут тест-чата.
        await session.commit()
    return answer


async def enabled_assistant(
    session_factory: async_sessionmaker[AsyncSession],
) -> tuple[Any, Any]:
    """Проект и ассистент с установленным и включённым демо-модулем."""
    workspace_id, assistant_id = await make_account_rows(session_factory)
    await install_module_row(session_factory, workspace_id)
    await assistant_module_row(session_factory, assistant_id, enabled=True)
    return workspace_id, assistant_id


async def busy_slot(context, arguments: dict) -> dict:
    """Инструмент модуля: время заняли между подбором и удержанием."""
    del context, arguments
    return {"error": {"code": "slot_unavailable", "message": "Время уже занято"}}


def register_busy_module() -> None:
    """Модуль с типизированной ошибкой: модуль на диске для такого теста не нужен."""
    manifest = ModuleManifest(
        key=BUSY_MODULE_KEY, name="Занятый слот", version="1.0.0", backend="module.py"
    )
    registry = ModuleRegistry(manifest, Path("."))
    registry.register_llm_tool(
        {
            "type": "function",
            "function": {
                "name": BUSY_TOOL_NAME,
                "description": "Удерживает слот записи.",
                "parameters": {"type": "object", "properties": {}},
            },
        },
        busy_slot,
    )
    module_store.add(registry.to_module())


def tool_message(chat: FakeChat) -> dict[str, Any]:
    """Последний результат инструмента, который пайплайн отдал модели."""
    [message] = [item for item in chat.messages[-1] if item.get("role") == "tool"]
    return message


async def test_enabled_module_tools_are_offered_to_model(
    modules_db: async_sessionmaker[AsyncSession],
) -> None:
    workspace_id, assistant_id = await enabled_assistant(modules_db)
    chat = FakeChat(answer="Завтра в 10:00 свободно.")

    await ask(modules_db, workspace_id, assistant_id, chat)

    names = [tool["function"]["name"] for tool in chat.tools[0]]
    assert names == ["create_lead", TOOL_NAME]
    assert chat.tools[0][1]["function"]["description"] == "Показывает свободное время демо-модуля."


async def test_disabled_module_tools_are_not_offered(
    modules_db: async_sessionmaker[AsyncSession],
) -> None:
    workspace_id, assistant_id = await make_account_rows(modules_db)
    await install_module_row(modules_db, workspace_id)
    await assistant_module_row(modules_db, assistant_id, enabled=False)
    chat = FakeChat(answer="Завтра в 10:00 свободно.")

    await ask(modules_db, workspace_id, assistant_id, chat)

    assert [tool["function"]["name"] for tool in chat.tools[0]] == ["create_lead"]


async def test_runtime_returns_tools_only_for_enabled_module(
    modules_db: async_sessionmaker[AsyncSession],
) -> None:
    workspace_id, assistant_id = await make_account_rows(modules_db)
    async with modules_db() as session:
        assistant = await session.get(Assistant, assistant_id)
    assert await module_runtime.llm_tools(session, assistant) == []

    await install_module_row(modules_db, workspace_id)
    await assistant_module_row(modules_db, assistant_id, enabled=True)
    async with modules_db() as session:
        assistant = await session.get(Assistant, assistant_id)
        [tool] = await module_runtime.llm_tools(session, assistant)
    assert tool.name == TOOL_NAME
    assert tool.handler is demo_module().offer_time


async def test_tool_call_is_dispatched_and_result_goes_back_to_model(
    modules_db: async_sessionmaker[AsyncSession],
) -> None:
    workspace_id, assistant_id = await enabled_assistant(modules_db)
    chat = FakeChat()
    chat.answers = ["", "Завтра в 10:00 свободно, закрепить?"]
    chat.tool_call_queue = [[ToolCall(name=TOOL_NAME, arguments={"date": "завтра"}, id="call_1")]]

    answer = await ask(modules_db, workspace_id, assistant_id, chat)

    # Текст клиенту — только сообщение модели, служебные поля инструмента не утекают.
    assert answer.answer == "Завтра в 10:00 свободно, закрепить?"
    assert "offer-42" not in answer.answer

    call = demo_module().TOOL_CALLS[-1]
    assert call["arguments"] == {"date": "завтра"}
    assert call["external_user_id"] == "777"
    assert call["channel"] == "telegram"

    assert len(chat.messages) == 2
    tool_call_message, result_message = chat.messages[-1][-2:]
    assert tool_call_message["role"] == "assistant"
    assert tool_call_message["tool_calls"][0]["id"] == "call_1"
    assert tool_call_message["tool_calls"][0]["function"]["name"] == TOOL_NAME
    assert result_message["role"] == "tool"
    assert result_message["tool_call_id"] == "call_1"
    payload = json.loads(result_message["content"])
    assert payload["reply"] == TOOL_REPLY
    assert payload["offer_id"] == "offer-42"


async def test_two_tool_steps_run_in_order(
    modules_db: async_sessionmaker[AsyncSession],
) -> None:
    workspace_id, assistant_id = await enabled_assistant(modules_db)
    seen = len(demo_module().TOOL_CALLS)
    chat = FakeChat()
    chat.answers = ["", "", "Свободно завтра и послезавтра."]
    chat.tool_call_queue = [
        [ToolCall(name=TOOL_NAME, arguments={"date": "завтра"}, id="call_1")],
        [ToolCall(name=TOOL_NAME, arguments={"date": "послезавтра"}, id="call_2")],
    ]

    answer = await ask(modules_db, workspace_id, assistant_id, chat)

    assert answer.answer == "Свободно завтра и послезавтра."
    assert len(chat.messages) == 3
    dates = [call["arguments"]["date"] for call in demo_module().TOOL_CALLS[seen:]]
    assert dates == ["завтра", "послезавтра"]
    assert [item["tool_call_id"] for item in chat.messages[-1] if item["role"] == "tool"] == [
        "call_1",
        "call_2",
    ]


async def test_tool_steps_stop_at_limit(
    modules_db: async_sessionmaker[AsyncSession],
) -> None:
    workspace_id, assistant_id = await enabled_assistant(modules_db)
    chat = FakeChat()
    chat.answers = [""] * (TOOL_MAX_STEPS + 2)
    chat.tool_call_queue = [
        [ToolCall(name=TOOL_NAME, arguments={"date": f"день-{index}"}, id=f"call_{index}")]
        for index in range(TOOL_MAX_STEPS + 2)
    ]

    answer = await ask(modules_db, workspace_id, assistant_id, chat)

    assert len(chat.messages) == TOOL_MAX_STEPS
    # Инструмент успел ответить: его готовая фраза честнее пустого «не нашёл ответа».
    assert answer.answer == TOOL_REPLY


async def test_failed_tool_returns_structured_error_and_keeps_pipeline(
    modules_db: async_sessionmaker[AsyncSession],
    caplog: pytest.LogCaptureFixture,
) -> None:
    workspace_id, assistant_id = await enabled_assistant(modules_db)
    chat = FakeChat()
    chat.answers = ["", "Не получилось проверить время, попробуйте ещё раз через минуту."]
    chat.tool_call_queue = [[ToolCall(name=TOOL_NAME, arguments={"fail": True}, id="call_7")]]

    answer = await ask(modules_db, workspace_id, assistant_id, chat)

    assert answer.answer == "Не получилось проверить время, попробуйте ещё раз через минуту."
    payload = json.loads(tool_message(chat)["content"])
    assert payload["error"]["code"] == "tool_failed"
    # Текст исключения остаётся в логе, а не в разговоре с моделью.
    assert "демо-сбой" not in tool_message(chat)["content"]
    assert "Инструмент demo_offer" in caplog.text


async def test_timed_out_tool_returns_structured_error(
    modules_db: async_sessionmaker[AsyncSession],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    workspace_id, assistant_id = await enabled_assistant(modules_db)
    monkeypatch.setattr(chat_pipeline, "TOOL_TIMEOUT_SECONDS", 0.01)
    chat = FakeChat()
    chat.answers = ["", "Проверить время не удалось, попробуйте ещё раз через минуту."]
    chat.tool_call_queue = [[ToolCall(name=TOOL_NAME, arguments={"slow": True}, id="call_8")]]

    answer = await ask(modules_db, workspace_id, assistant_id, chat)

    assert answer.answer == "Проверить время не удалось, попробуйте ещё раз через минуту."
    payload = json.loads(tool_message(chat)["content"])
    assert payload["error"]["code"] == "tool_timeout"


async def test_unknown_tool_gets_structured_error(
    modules_db: async_sessionmaker[AsyncSession],
) -> None:
    workspace_id, assistant_id = await enabled_assistant(modules_db)
    chat = FakeChat()
    chat.answers = ["", "Записать не получилось."]
    chat.tool_call_queue = [[ToolCall(name="booking_hold", arguments={}, id="call_9")]]

    await ask(modules_db, workspace_id, assistant_id, chat)

    payload = json.loads(tool_message(chat)["content"])
    assert payload["error"]["code"] == "unknown_tool"


async def test_two_tool_failures_in_a_row_escalate_to_admins(
    modules_db: async_sessionmaker[AsyncSession],
) -> None:
    """Два сбоя подряд: администратору — карточка, клиенту — честный текст."""
    workspace_id, assistant_id = await enabled_assistant(modules_db)
    chat = FakeChat()
    chat.answers = [
        "",
        "",
        "Окно подержим за вами, передам заявку Дарье — она подтвердит окно.",
    ]
    chat.tool_call_queue = [
        [ToolCall(name=TOOL_NAME, arguments={"fail": True}, id="call_1")],
        [ToolCall(name=TOOL_NAME, arguments={"fail": True}, id="call_2")],
    ]

    answer = await ask(modules_db, workspace_id, assistant_id, chat)

    assert answer.escalated is True
    assert answer.escalation_reason == TOOL_FAILURE_REASON
    # Обещание модели не доходит до клиента: он получает честное состояние.
    assert answer.answer == HONEST_RETRY_REPLY
    for fragment in ("дарье", "подержим", "подтвердит"):
        assert fragment not in answer.answer.lower()


async def test_single_tool_failure_does_not_escalate(
    modules_db: async_sessionmaker[AsyncSession],
) -> None:
    """Опечатка модели — не повод звать администратора: серия прервана успехом."""
    workspace_id, assistant_id = await enabled_assistant(modules_db)
    chat = FakeChat()
    chat.answers = ["", "Завтра в 10:00 свободно — закрепить?"]
    chat.tool_call_queue = [
        [
            ToolCall(name=TOOL_NAME, arguments={"fail": True}, id="call_1"),
            ToolCall(name=TOOL_NAME, arguments={"date": "завтра"}, id="call_2"),
        ]
    ]

    answer = await ask(modules_db, workspace_id, assistant_id, chat)

    assert answer.escalated is False
    assert answer.escalation_reason is None
    assert answer.answer == "Завтра в 10:00 свободно — закрепить?"


async def test_typed_tool_error_does_not_escalate(
    modules_db: async_sessionmaker[AsyncSession],
) -> None:
    """Занятый слот — ответ модуля, а не сбой вызова: администратора не тревожим."""
    register_busy_module()
    workspace_id, assistant_id = await make_account_rows(modules_db)
    await install_module_row(modules_db, workspace_id, key=BUSY_MODULE_KEY)
    await assistant_module_row(modules_db, assistant_id, key=BUSY_MODULE_KEY, enabled=True)
    chat = FakeChat()
    chat.answers = ["", "", "Слот занят, выберите, пожалуйста, другое окно."]
    chat.tool_call_queue = [
        [ToolCall(name=BUSY_TOOL_NAME, arguments={}, id="call_1")],
        [ToolCall(name=BUSY_TOOL_NAME, arguments={}, id="call_2")],
    ]

    answer = await ask(modules_db, workspace_id, assistant_id, chat)

    assert answer.escalated is False
    assert answer.answer == "Слот занят, выберите, пожалуйста, другое окно."


async def test_client_parses_tool_call_id_and_keeps_tool_messages() -> None:
    """LLM-клиент разбирает `id` вызова и отправляет сообщения роли `tool` как есть."""
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "role": "assistant",
                            "content": "",
                            "tool_calls": [
                                {
                                    "id": "call_42",
                                    "type": "function",
                                    "function": {
                                        "name": "booking_free_slots",
                                        "arguments": '{"date": "завтра"}',
                                    },
                                }
                            ],
                        }
                    }
                ]
            },
        )

    messages = [
        {"role": "user", "content": "Хочу записаться"},
        {"role": "assistant", "content": "", "tool_calls": [{"id": "call_42"}]},
        {"role": "tool", "tool_call_id": "call_42", "content": '{"free": true}'},
    ]
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http_client:
        client = OpenCodeGoClient(
            base_url="https://llm.test/v1", api_key="key", http_client=http_client
        )
        result = await client.chat_with_tools(messages, model="chat-model", tools=[])

    [call] = result.tool_calls
    assert call.id == "call_42"
    assert call.name == "booking_free_slots"
    assert call.arguments == {"date": "завтра"}
    payload = json.loads(requests[0].content)
    assert payload["messages"][2] == {
        "role": "tool",
        "tool_call_id": "call_42",
        "content": '{"free": true}',
    }
