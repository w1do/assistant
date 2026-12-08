"""Ноды модулей в сценариях и callback-кнопки модуля в Telegram."""

import sys
from dataclasses import dataclass
from typing import Any
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.core.modules import runtime as module_runtime
from app.core.modules.registry import module_store
from app.modules.assistants.models import Assistant
from app.modules.scenarios.engine import ScenarioEngine
from app.modules.scenarios.schemas import ScenarioGraph
from app.modules.scenarios.state import DialogKey, MemoryDialogStateStore
from app.modules.telegram import handler as telegram_handler
from app.shared.enums import Channel
from tests.conftest import (
    FakeCache,
)
from tests.modules_support import (  # noqa: F401 - фикстуры импортируются в тест
    DEMO_KEY,
    assistant_module_row,
    install_module_row,
    make_account_rows,
    modules_app_fixture,
    modules_client_fixture,
    modules_db_fixture,
    modules_env_fixture,
)

CHAT_ID = 777


def module_graph(node_type: str = "demo", *, data: dict | None = None, text: str = "") -> dict:
    return {
        "nodes": [
            {
                "id": "start",
                "type": node_type,
                "data": data if data is not None else {"text": "Выберите свободный слот"},
                "text": text,
                "buttons": [],
                "action": {"kind": "none"},
                "position": {"x": 0, "y": 0},
            }
        ],
        "edges": [],
        "meta": {"schema_version": "1", "start_node_id": "start"},
    }


def dialog_key() -> DialogKey:
    return DialogKey(assistant_id=uuid4(), channel=Channel.TELEGRAM, external_user_id="42")


def demo_module() -> Any:
    return sys.modules["ext_modules.demo"]


def test_registered_module_node_passes_validation(modules_db) -> None:
    graph = ScenarioGraph.model_validate(module_graph())

    assert graph.nodes[0].type == "demo"
    assert graph.nodes[0].data == {"text": "Выберите свободный слот"}


def test_unknown_node_type_rejected(modules_db) -> None:
    with pytest.raises(ValidationError, match="не зарегистрирован"):
        ScenarioGraph.model_validate(module_graph("unknown"))


def test_module_node_data_checked_by_schema(modules_db) -> None:
    graph = ScenarioGraph.model_validate(module_graph(data={"text": "ok"}))
    assert graph.nodes[0].data == {"text": "ok"}
    with pytest.raises(ValidationError):
        ScenarioGraph.model_validate(module_graph(data={"unknown": "поле"}))


async def test_engine_executes_module_node(modules_db) -> None:
    definition = module_store.get(DEMO_KEY).scenario_nodes["demo"]
    engine = ScenarioEngine(MemoryDialogStateStore(), node_executors={"demo": definition.execute})
    graph = ScenarioGraph.model_validate(module_graph())

    result = await engine.start(graph, scenario_id=uuid4(), key=dialog_key())

    assert [output.text for output in result.outputs] == ["Выберите свободный слот"]


async def test_engine_falls_back_when_module_disabled(modules_db) -> None:
    """Модуль выключен: нода отдаёт свой текст и не роняет сценарий."""
    engine = ScenarioEngine(MemoryDialogStateStore(), node_executors={})
    graph = ScenarioGraph.model_validate(module_graph(text="Модуль выключен"))

    result = await engine.start(graph, scenario_id=uuid4(), key=dialog_key())

    assert [output.text for output in result.outputs] == ["Модуль выключен"]
    assert result.finished is True


async def test_node_executors_respect_assistant_toggle(modules_db) -> None:
    workspace_id, assistant_id = await make_account_rows(modules_db)
    await install_module_row(modules_db, workspace_id)

    async with modules_db() as session:
        assistant = await session.get(Assistant, assistant_id)
        assert await module_runtime.scenario_node_executors(session, assistant) == {}

    await assistant_module_row(modules_db, assistant_id, enabled=True)
    async with modules_db() as session:
        assistant = await session.get(Assistant, assistant_id)
        executors = await module_runtime.scenario_node_executors(session, assistant)
    assert set(executors) == {"demo"}


@dataclass
class HandlerDeps:
    """Минимум зависимостей handle_update для ветки callback-кнопок."""

    session_factory: Any
    telegram_factory: Any
    cache: Any
    job_queue: Any = None


def callback_update(data: str, *, update_id: int = 1) -> dict:
    return {
        "update_id": update_id,
        "callback_query": {
            "id": f"callback-{update_id}",
            "from": {"id": CHAT_ID, "is_bot": False, "username": "client"},
            "message": {"chat": {"id": CHAT_ID, "type": "private"}},
            "data": data,
        },
    }


async def test_telegram_callback_reaches_module(modules_db, telegram) -> None:
    workspace_id, assistant_id = await make_account_rows(modules_db)
    await install_module_row(modules_db, workspace_id)
    await assistant_module_row(modules_db, assistant_id, enabled=True)
    deps = HandlerDeps(
        session_factory=modules_db, telegram_factory=telegram.factory, cache=FakeCache()
    )

    await telegram_handler.handle_update(deps, assistant_id, callback_update("mod:demo:ping:pong"))

    assert demo_module().CALLBACKS[-1] == "pong"
    assert "demo:pong" in telegram.messages_to(CHAT_ID)


async def test_telegram_callback_ignored_when_module_disabled(modules_db, telegram) -> None:
    workspace_id, assistant_id = await make_account_rows(modules_db)
    await install_module_row(modules_db, workspace_id)
    await assistant_module_row(modules_db, assistant_id, enabled=False)
    deps = HandlerDeps(
        session_factory=modules_db, telegram_factory=telegram.factory, cache=FakeCache()
    )

    await telegram_handler.handle_update(deps, assistant_id, callback_update("mod:demo:ping:off"))

    assert telegram.messages_to(CHAT_ID) == []


def message_update(text: str, *, update_id: int = 1) -> dict:
    return {
        "update_id": update_id,
        "message": {
            "message_id": 11,
            "from": {"id": CHAT_ID, "is_bot": False, "username": "client", "first_name": "Клиент"},
            "chat": {"id": CHAT_ID, "type": "private"},
            "text": text,
        },
    }


def contact_update(phone: str = "+79990001122") -> dict:
    update = message_update("", update_id=2)
    update["message"].pop("text")
    update["message"]["contact"] = {
        "phone_number": phone,
        "user_id": CHAT_ID,
        "first_name": "Клиент",
    }
    return update


def module_deps(worker_deps, session_factory):
    """Зависимости handle_update на базе модульной БД: без сети и без LLM-ключа."""
    from dataclasses import replace

    return replace(worker_deps, session_factory=session_factory)


async def test_telegram_message_reaches_module(modules_db, worker_deps, telegram) -> None:
    workspace_id, assistant_id = await make_account_rows(modules_db)
    await install_module_row(modules_db, workspace_id)
    await assistant_module_row(modules_db, assistant_id, enabled=True)

    await telegram_handler.handle_update(
        module_deps(worker_deps, modules_db), assistant_id, message_update("demo")
    )

    assert demo_module().MESSAGES[-1]["text"] == "demo"
    assert "demo:message" in telegram.messages_to(CHAT_ID)


async def test_telegram_contact_reaches_module(modules_db, worker_deps, telegram) -> None:
    workspace_id, assistant_id = await make_account_rows(modules_db)
    await install_module_row(modules_db, workspace_id)
    await assistant_module_row(modules_db, assistant_id, enabled=True)

    await telegram_handler.handle_update(
        module_deps(worker_deps, modules_db), assistant_id, contact_update()
    )

    assert demo_module().MESSAGES[-1]["contact"]["phone_number"] == "+79990001122"
    assert "demo:contact" in telegram.messages_to(CHAT_ID)


async def test_telegram_message_skipped_when_module_disabled(
    modules_db, worker_deps, telegram
) -> None:
    workspace_id, assistant_id = await make_account_rows(modules_db)
    await install_module_row(modules_db, workspace_id)
    await assistant_module_row(modules_db, assistant_id, enabled=False)
    seen = len(demo_module().MESSAGES)

    await telegram_handler.handle_update(
        module_deps(worker_deps, modules_db), assistant_id, message_update("demo")
    )

    assert len(demo_module().MESSAGES) == seen
    assert "demo:message" not in telegram.messages_to(CHAT_ID)


async def test_telegram_text_not_claimed_goes_to_pipeline(
    modules_db, worker_deps, telegram
) -> None:
    workspace_id, assistant_id = await make_account_rows(modules_db)
    await install_module_row(modules_db, workspace_id)
    await assistant_module_row(modules_db, assistant_id, enabled=True)

    await telegram_handler.handle_update(
        module_deps(worker_deps, modules_db), assistant_id, message_update("привет")
    )

    assert demo_module().MESSAGES[-1]["text"] == "привет"
    assert "demo:message" not in telegram.messages_to(CHAT_ID)
    # Сообщение не забрал модуль: ответ пришёл обычным путём (LLM не настроен).
    assert telegram.messages_to(CHAT_ID)
