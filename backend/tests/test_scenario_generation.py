"""AI-генерация черновиков: каталог заготовок, ретраи, лимиты и применение к ассистенту."""

import copy
import json
from typing import Any

import pytest
from fastapi import FastAPI
from httpx import AsyncClient

from app.core.config import get_settings
from app.modules.scenarios.prompts import TEMPLATES
from app.modules.scenarios.schemas import ScenarioGraph
from app.modules.scenarios.validation import validate_graph
from app.shared.llm.base import ChatResult
from app.shared.llm.deps import get_chat_client_factory
from tests.conftest import (
    add_member,
    auth_headers,
    create_assistant,
    create_workspace,
    register_and_login,
)


@pytest.fixture(autouse=True)
def llm_env(monkeypatch) -> None:
    monkeypatch.setenv("OPENCODE_GO_BASE_URL", "https://llm.test/v1")
    monkeypatch.setenv("OPENCODE_GO_API_KEY", "global-key")
    monkeypatch.setenv("LLM_CHAT_MODEL", "chat-model")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


class GenerationChat:
    """LLM для генерации: отдаёт заготовленные ответы по очереди и помнит запросы."""

    def __init__(self, answers: list[str] | None = None) -> None:
        self.answers = list(answers or [])
        self.calls: list[list[dict[str, str]]] = []

    async def chat(self, messages: list[dict[str, str]], *, model: str) -> str:
        self.calls.append(messages)
        if not self.answers:
            return "{}"
        return self.answers[0] if len(self.answers) == 1 else self.answers.pop(0)

    async def chat_with_tools(
        self, messages: list[dict[str, str]], *, model: str, tools: list[dict]
    ) -> ChatResult:
        return ChatResult(content=await self.chat(messages, model=model))


def use_chat(app: FastAPI, chat: GenerationChat) -> None:
    app.dependency_overrides[get_chat_client_factory] = lambda: lambda credentials: chat


def template_answer(index: int = 0) -> str:
    return json.dumps(TEMPLATES[index].graph, ensure_ascii=False)


def warning_graph() -> dict[str, Any]:
    """Граф по схеме, но у лишней кнопки нет ветки — валидатор даёт предупреждение."""
    payload = copy.deepcopy(TEMPLATES[0].graph)
    payload["nodes"][0]["buttons"].append({"id": "other", "label": "Другое"})
    return payload


async def setup_workspace(
    client: AsyncClient, superadmin: dict, name: str = "AI-сценарии"
) -> tuple[dict, dict]:
    workspace = await create_workspace(client, superadmin["token"], name)
    assistant = await create_assistant(
        client, superadmin["token"], workspace["id"], name="Бот с AI-сценариями"
    )
    return workspace, assistant


async def generate(client: AsyncClient, token: str, workspace_id: str, prompt: str, **extra: Any):
    return await client.post(
        f"/api/v1/workspaces/{workspace_id}/scenarios/generate",
        json={"prompt": prompt, **extra},
        headers=auth_headers(token),
    )


# --- каталог заготовок ---


async def test_templates_catalog_without_llm(
    client: AsyncClient, superadmin: dict, app: FastAPI
) -> None:
    workspace, _ = await setup_workspace(client, superadmin)
    chat = GenerationChat([template_answer()])
    use_chat(app, chat)

    response = await client.get(
        f"/api/v1/workspaces/{workspace['id']}/scenarios/templates",
        headers=auth_headers(superadmin["token"]),
    )
    assert response.status_code == 200, response.text
    templates = response.json()
    assert [item["id"] for item in templates] == [
        "greeting",
        "discount",
        "rudeness",
        "auto_service",
    ]
    for item in templates:
        graph = ScenarioGraph.model_validate(item["graph"])
        assert validate_graph(graph) == []
        assert item["prompt"]
    assert chat.calls == []


# --- успешная генерация и сохранение черновика ---


async def test_generation_saves_draft_with_warnings(
    client: AsyncClient, superadmin: dict, app: FastAPI
) -> None:
    workspace, _ = await setup_workspace(client, superadmin)
    chat = GenerationChat([json.dumps(warning_graph(), ensure_ascii=False)])
    use_chat(app, chat)

    response = await generate(
        client, superadmin["token"], workspace["id"], "Собери приветствие", name="Приветствие"
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["attempts"] == 1
    assert body["scenario"]["name"] == "Приветствие"
    assert body["scenario"]["status"] == "draft"
    assert body["scenario"]["current_version"] == 0
    assert body["scenario"]["is_read_only"] is False
    assert len(body["draft_graph"]["nodes"]) == 3
    assert {issue["code"] for issue in body["warnings"]} == {"button_without_branch"}

    system = chat.calls[0][0]["content"]
    assert "Пример «Приветствие»" in system
    assert '"schema_version": "1"' in system
    assert chat.calls[0][-1] == {"role": "user", "content": "Собери приветствие"}
    assert chat.calls[0][1]["role"] == "user"

    detail = await client.get(
        f"/api/v1/workspaces/{workspace['id']}/scenarios/{body['scenario']['id']}",
        headers=auth_headers(superadmin["token"]),
    )
    assert detail.status_code == 200
    assert len(detail.json()["draft_graph"]["nodes"]) == 3
    assert "button_without_branch" in {issue["code"] for issue in detail.json()["validation"]}

    versions = await client.get(
        f"/api/v1/workspaces/{workspace['id']}/scenarios/{body['scenario']['id']}/versions",
        headers=auth_headers(superadmin["token"]),
    )
    assert versions.json() == []


# --- невалидный ответ модели и ретраи ---


async def test_generation_retries_after_invalid_answer(
    client: AsyncClient, superadmin: dict, app: FastAPI
) -> None:
    workspace, _ = await setup_workspace(client, superadmin)
    chat = GenerationChat(["Вот ваш сценарий, но это не JSON.", template_answer()])
    use_chat(app, chat)

    response = await generate(client, superadmin["token"], workspace["id"], "Приветствие")
    assert response.status_code == 201, response.text
    assert response.json()["attempts"] == 2
    assert len(chat.calls) == 2

    retry = chat.calls[1]
    assert retry[1] == {"role": "user", "content": "Приветствие"}
    assert retry[2] == {"role": "assistant", "content": "Вот ваш сценарий, но это не JSON."}
    assert "не прошёл проверку" in retry[3]["content"]
    assert "не является JSON-объектом" in retry[3]["content"]


async def test_generation_fails_after_retries(
    client: AsyncClient, superadmin: dict, app: FastAPI
) -> None:
    workspace, _ = await setup_workspace(client, superadmin)
    empty_graph = json.dumps({"nodes": [], "edges": [], "meta": {"schema_version": "1"}})
    chat = GenerationChat([empty_graph] * 3)
    use_chat(app, chat)

    response = await generate(client, superadmin["token"], workspace["id"], "Пустой ответ")
    assert response.status_code == 422, response.text
    error = response.json()["error"]
    assert error["code"] == "scenario_generation_failed"
    assert error["details"]["attempts"] == 3
    assert "нет ни одной ноды" in error["details"]["reason"]
    assert len(chat.calls) == 3

    listing = await client.get(
        f"/api/v1/workspaces/{workspace['id']}/scenarios",
        headers=auth_headers(superadmin["token"]),
    )
    assert listing.json() == []


async def test_generation_rejects_graph_over_nodes_limit(
    client: AsyncClient, superadmin: dict, app: FastAPI, monkeypatch
) -> None:
    monkeypatch.setenv("SCENARIO_NODES_LIMIT", "2")
    get_settings.cache_clear()
    workspace, _ = await setup_workspace(client, superadmin)
    graph = template_answer(index=3)  # у заготовки автосервиса 4 ноды
    chat = GenerationChat([graph] * 3)
    use_chat(app, chat)

    response = await generate(client, superadmin["token"], workspace["id"], "Автосервис")
    assert response.status_code == 422, response.text
    error = response.json()["error"]
    assert "нод больше лимита (4 > 2)" in error["details"]["reason"]
    assert len(chat.calls) == 3


# --- лимит генераций ---


async def test_generation_limit_reached(
    client: AsyncClient, superadmin: dict, app: FastAPI, monkeypatch
) -> None:
    monkeypatch.setenv("SCENARIO_GENERATION_LIMIT", "1")
    get_settings.cache_clear()
    workspace, _ = await setup_workspace(client, superadmin)
    chat = GenerationChat([template_answer()])
    use_chat(app, chat)

    first = await generate(client, superadmin["token"], workspace["id"], "Приветствие")
    assert first.status_code == 201, first.text

    second = await generate(client, superadmin["token"], workspace["id"], "Ещё сценарий")
    assert second.status_code == 409, second.text
    error = second.json()["error"]
    assert error["code"] == "scenario_generation_limit_reached"
    assert error["details"] == {"limit": 1, "current": 1}
    assert len(chat.calls) == 1

    listing = await client.get(
        f"/api/v1/workspaces/{workspace['id']}/scenarios",
        headers=auth_headers(superadmin["token"]),
    )
    assert len(listing.json()) == 1


async def test_failed_generation_does_not_consume_limit(
    client: AsyncClient, superadmin: dict, app: FastAPI, monkeypatch
) -> None:
    monkeypatch.setenv("SCENARIO_GENERATION_LIMIT", "1")
    get_settings.cache_clear()
    workspace, _ = await setup_workspace(client, superadmin)
    chat = GenerationChat(["не JSON"] * 3)
    use_chat(app, chat)

    failed = await generate(client, superadmin["token"], workspace["id"], "Черновик")
    assert failed.status_code == 422

    chat.answers = [template_answer()]
    succeeded = await generate(client, superadmin["token"], workspace["id"], "Приветствие")
    assert succeeded.status_code == 201, succeeded.text


# --- применение к ассистенту без публикации ---


async def test_apply_activates_draft_without_publication(
    client: AsyncClient, superadmin: dict, app: FastAPI
) -> None:
    workspace, assistant = await setup_workspace(client, superadmin)
    chat = GenerationChat([template_answer()])
    use_chat(app, chat)

    created = await generate(client, superadmin["token"], workspace["id"], "Приветствие")
    assert created.status_code == 201, created.text
    scenario_id = created.json()["scenario"]["id"]
    base = f"/api/v1/workspaces/{workspace['id']}/scenarios"

    applied = await client.post(
        f"{base}/{scenario_id}/apply",
        json={"assistant_id": assistant["id"]},
        headers=auth_headers(superadmin["token"]),
    )
    assert applied.status_code == 200, applied.text
    body = applied.json()
    assert body["scenario"]["status"] == "draft"
    assert body["scenario"]["current_version"] == 0
    assert body["activation"]["scenario_status"] == "draft"
    assert body["activation"]["is_enabled"] is True
    assert body["activation"]["assistant_id"] == assistant["id"]

    versions = await client.get(
        f"{base}/{scenario_id}/versions", headers=auth_headers(superadmin["token"])
    )
    assert versions.json() == []

    activations = await client.get(
        f"/api/v1/workspaces/{workspace['id']}/assistants/{assistant['id']}/scenarios",
        headers=auth_headers(superadmin["token"]),
    )
    assert [item["scenario_id"] for item in activations.json()] == [scenario_id]

    again = await client.post(
        f"{base}/{scenario_id}/apply",
        json={"assistant_id": assistant["id"]},
        headers=auth_headers(superadmin["token"]),
    )
    assert again.status_code == 200
    assert again.json()["activation"]["id"] == body["activation"]["id"]


async def test_generation_and_apply_require_admin(
    client: AsyncClient, superadmin: dict, app: FastAPI
) -> None:
    workspace, assistant = await setup_workspace(client, superadmin)
    editor = await register_and_login(client, email="editor-scenarios@example.com")
    await add_member(
        client,
        owner_token=superadmin["token"],
        workspace_id=workspace["id"],
        user=editor,
        role="editor",
    )
    chat = GenerationChat([template_answer()])
    use_chat(app, chat)
    base = f"/api/v1/workspaces/{workspace['id']}/scenarios"

    denied = await generate(client, editor["token"], workspace["id"], "Приветствие")
    assert denied.status_code == 403
    assert chat.calls == []

    creating = await client.post(
        f"{base}",
        json={"name": "Черновик"},
        headers=auth_headers(superadmin["token"]),
    )
    assert creating.status_code == 201
    apply_denied = await client.post(
        f"{base}/{creating.json()['id']}/apply",
        json={"assistant_id": assistant["id"]},
        headers=auth_headers(editor["token"]),
    )
    assert apply_denied.status_code == 403
