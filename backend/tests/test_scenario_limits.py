"""Лимиты сценариев и нод: 409 с текущим лимитом и read-only при понижении тарифа."""

from typing import Any

from fastapi import FastAPI
from httpx import AsyncClient

from app.core.config import get_settings
from app.shared.llm.base import ChatResult
from app.shared.llm.deps import get_chat_client_factory
from tests.conftest import auth_headers, create_workspace


def graph_with_nodes(count: int) -> dict[str, Any]:
    """Цепочка нод со связями «продолжить сразу»: валидный граф на любое число нод."""
    nodes = [
        {
            "id": f"n{index}",
            "type": "message",
            "text": f"Ответ {index}",
            "buttons": [],
            "action": {"kind": "none"},
            "position": {"x": index * 200, "y": 0},
        }
        for index in range(count)
    ]
    edges = [
        {
            "id": f"e{index}",
            "source": f"n{index}",
            "target": f"n{index + 1}",
            "mode": "continue",
            "condition": None,
        }
        for index in range(count - 1)
    ]
    return {"nodes": nodes, "edges": edges, "meta": {"schema_version": "1", "start_node_id": "n0"}}


async def create_scenario(
    client: AsyncClient, token: str, workspace_id: str, name: str, priority: int = 0
) -> dict:
    response = await client.post(
        f"/api/v1/workspaces/{workspace_id}/scenarios",
        json={"name": name, "priority": priority},
        headers=auth_headers(token),
    )
    assert response.status_code == 201, response.text
    return response.json()


async def patch_graph(
    client: AsyncClient, token: str, workspace_id: str, scenario_id: str, graph: dict
):
    return await client.patch(
        f"/api/v1/workspaces/{workspace_id}/scenarios/{scenario_id}",
        json={"graph": graph},
        headers=auth_headers(token),
    )


async def list_scenarios(client: AsyncClient, token: str, workspace_id: str) -> list[dict]:
    response = await client.get(
        f"/api/v1/workspaces/{workspace_id}/scenarios", headers=auth_headers(token)
    )
    assert response.status_code == 200, response.text
    return response.json()


async def test_scenario_limit_reached(client: AsyncClient, superadmin: dict, monkeypatch) -> None:
    monkeypatch.setenv("SCENARIO_LIMIT", "1")
    get_settings.cache_clear()
    workspace = await create_workspace(client, superadmin["token"], "Лимит сценариев")

    await create_scenario(client, superadmin["token"], workspace["id"], "Первый")
    blocked = await client.post(
        f"/api/v1/workspaces/{workspace['id']}/scenarios",
        json={"name": "Второй"},
        headers=auth_headers(superadmin["token"]),
    )
    assert blocked.status_code == 409, blocked.text
    error = blocked.json()["error"]
    assert error["code"] == "scenario_limit_reached"
    assert error["details"] == {"limit": 1, "current": 1}
    assert len(await list_scenarios(client, superadmin["token"], workspace["id"])) == 1


async def test_nodes_limit_reached_on_graph_save(
    client: AsyncClient, superadmin: dict, monkeypatch
) -> None:
    monkeypatch.setenv("SCENARIO_NODES_LIMIT", "2")
    get_settings.cache_clear()
    workspace = await create_workspace(client, superadmin["token"], "Лимит нод")
    scenario = await create_scenario(client, superadmin["token"], workspace["id"], "Цепочка")

    response = await patch_graph(
        client, superadmin["token"], workspace["id"], scenario["id"], graph_with_nodes(3)
    )
    assert response.status_code == 409, response.text
    error = response.json()["error"]
    assert error["code"] == "scenario_nodes_limit_reached"
    assert error["details"] == {"limit": 2, "current": 3}

    detail = await client.get(
        f"/api/v1/workspaces/{workspace['id']}/scenarios/{scenario['id']}",
        headers=auth_headers(superadmin["token"]),
    )
    assert detail.json()["draft_graph"] is None

    allowed = await patch_graph(
        client, superadmin["token"], workspace["id"], scenario["id"], graph_with_nodes(2)
    )
    assert allowed.status_code == 200, allowed.text
    assert len(allowed.json()["draft_graph"]["nodes"]) == 2


async def test_generation_blocked_by_scenario_limit(
    client: AsyncClient, superadmin: dict, app: FastAPI, monkeypatch
) -> None:
    monkeypatch.setenv("SCENARIO_LIMIT", "1")
    get_settings.cache_clear()
    workspace = await create_workspace(client, superadmin["token"], "Лимит и генерация")
    await create_scenario(client, superadmin["token"], workspace["id"], "Единственный")

    class UnavailableChat:
        async def chat(self, messages, *, model: str) -> str:
            raise AssertionError("LLM не должен вызываться при превышенном лимите")

        async def chat_with_tools(self, messages, *, model, tools) -> ChatResult:
            raise AssertionError("LLM не должен вызываться при превышенном лимите")

    app.dependency_overrides[get_chat_client_factory] = lambda: (
        lambda credentials: UnavailableChat()
    )
    response = await client.post(
        f"/api/v1/workspaces/{workspace['id']}/scenarios/generate",
        json={"prompt": "Собери сценарий"},
        headers=auth_headers(superadmin["token"]),
    )
    assert response.status_code == 409, response.text
    assert response.json()["error"]["code"] == "scenario_limit_reached"


async def test_read_only_after_limit_downgrade(
    client: AsyncClient, superadmin: dict, monkeypatch
) -> None:
    monkeypatch.setenv("SCENARIO_LIMIT", "3")
    get_settings.cache_clear()
    workspace = await create_workspace(client, superadmin["token"], "Понижение лимита")
    first = await create_scenario(client, superadmin["token"], workspace["id"], "Первый", 10)
    second = await create_scenario(client, superadmin["token"], workspace["id"], "Второй", 5)
    third = await create_scenario(client, superadmin["token"], workspace["id"], "Третий", 0)

    initial = {
        item["name"]: item["is_read_only"]
        for item in await list_scenarios(client, superadmin["token"], workspace["id"])
    }
    assert initial == {"Первый": False, "Второй": False, "Третий": False}

    monkeypatch.setenv("SCENARIO_LIMIT", "2")
    get_settings.cache_clear()
    downgraded = await list_scenarios(client, superadmin["token"], workspace["id"])
    assert {item["name"]: item["is_read_only"] for item in downgraded} == {
        "Первый": False,
        "Второй": False,
        "Третий": True,
    }

    renamed = await client.patch(
        f"/api/v1/workspaces/{workspace['id']}/scenarios/{third['id']}",
        json={"name": "Нельзя"},
        headers=auth_headers(superadmin["token"]),
    )
    assert renamed.status_code == 409
    assert renamed.json()["error"]["code"] == "scenario_read_only"

    saved = await patch_graph(
        client, superadmin["token"], workspace["id"], third["id"], graph_with_nodes(1)
    )
    assert saved.status_code == 409
    assert saved.json()["error"]["code"] == "scenario_read_only"

    published = await client.post(
        f"/api/v1/workspaces/{workspace['id']}/scenarios/{third['id']}/publish",
        headers=auth_headers(superadmin["token"]),
    )
    assert published.status_code == 409
    assert published.json()["error"]["code"] == "scenario_read_only"

    editable = await patch_graph(
        client, superadmin["token"], workspace["id"], first["id"], graph_with_nodes(2)
    )
    assert editable.status_code == 200, editable.text

    deleted = await client.delete(
        f"/api/v1/workspaces/{workspace['id']}/scenarios/{third['id']}",
        headers=auth_headers(superadmin["token"]),
    )
    assert deleted.status_code == 204
    left = await list_scenarios(client, superadmin["token"], workspace["id"])
    assert {item["id"]: item["is_read_only"] for item in left} == {
        first["id"]: False,
        second["id"]: False,
    }
