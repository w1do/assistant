"""Конструктор сценариев: схема v1, валидатор графа, публикация, версии и активация."""

from typing import Any
from uuid import uuid4

import pytest
from httpx import AsyncClient
from pydantic import ValidationError

from app.core.errors import ValidationFailedError
from app.modules.scenarios.schemas import (
    AWAIT_INPUT_TTL_MINUTES,
    MAX_BUTTONS_PER_NODE,
    MAX_NODE_TEXT_LENGTH,
    ScenarioGraph,
    parse_graph,
)
from app.modules.scenarios.validation import validate_graph
from tests.conftest import (
    add_member,
    auth_headers,
    create_assistant,
    create_workspace,
    register_and_login,
)


def graph_payload() -> dict[str, Any]:
    """Валидный граф: приветствие с двумя кнопками и двумя ветками."""
    return {
        "nodes": [
            {
                "id": "start",
                "type": "message",
                "text": "Здравствуйте! Чем помочь?",
                "buttons": [
                    {"id": "price", "label": "Цена"},
                    {"id": "human", "label": "Оператор"},
                ],
                "action": {"kind": "none"},
                "position": {"x": 0, "y": 0},
            },
            {
                "id": "price",
                "type": "message",
                "text": "Цена — 1000 ₽.",
                "buttons": [],
                "action": {"kind": "collect_lead"},
                "position": {"x": 200, "y": 0},
            },
            {
                "id": "human",
                "type": "message",
                "text": "Передаю диалог оператору.",
                "buttons": [],
                "action": {"kind": "handoff"},
                "position": {"x": 200, "y": 120},
            },
        ],
        "edges": [
            {
                "id": "e-price",
                "source": "start",
                "target": "price",
                "mode": "await_input",
                "condition": {"button_id": "price"},
            },
            {
                "id": "e-human",
                "source": "start",
                "target": "human",
                "mode": "await_input",
                "condition": {"button_id": "human"},
            },
        ],
        "meta": {"schema_version": "1", "start_node_id": "start"},
    }


def valid_graph() -> ScenarioGraph:
    return ScenarioGraph.model_validate(graph_payload())


def issue_codes(issues) -> set[str]:
    return {issue.code for issue in issues}


# --- схема v1 ---


def test_schema_roundtrip_keeps_payload() -> None:
    payload = graph_payload()
    graph = ScenarioGraph.model_validate(payload)
    restored = ScenarioGraph.model_validate(graph.model_dump(mode="json"))
    assert restored == graph
    assert parse_graph(payload) == graph
    assert parse_graph(None) is None


def test_schema_limits_are_fixed() -> None:
    assert MAX_NODE_TEXT_LENGTH == 1024
    assert MAX_BUTTONS_PER_NODE == 6
    assert AWAIT_INPUT_TTL_MINUTES == 15


@pytest.mark.parametrize(
    "mutate",
    [
        lambda payload: payload.update({"extra": True}),
        lambda payload: payload["nodes"][0].update({"text": "a" * 1025}),
        lambda payload: payload["nodes"][0].update(
            {"buttons": [{"id": f"b{index}", "label": f"Кнопка {index}"} for index in range(7)]}
        ),
        lambda payload: payload["nodes"][0].update({"action": {"kind": "unknown"}}),
        lambda payload: payload["edges"][0].update({"mode": "instant"}),
        lambda payload: payload["meta"].update({"schema_version": "2"}),
    ],
)
def test_schema_rejects_invalid_document(mutate) -> None:
    payload = graph_payload()
    mutate(payload)
    with pytest.raises(ValidationError):
        ScenarioGraph.model_validate(payload)


def test_parse_graph_rejects_unknown_version() -> None:
    with pytest.raises(ValidationFailedError):
        parse_graph({"nodes": [], "edges": [], "meta": {"schema_version": "3"}})


def test_parse_graph_fills_schema_version_for_legacy_document() -> None:
    payload = graph_payload()
    payload["meta"].pop("schema_version")
    assert parse_graph(payload) == valid_graph()


# --- валидатор графа ---


def test_validator_accepts_valid_graph() -> None:
    assert validate_graph(valid_graph()) == []


def test_validator_requires_start_node() -> None:
    assert issue_codes(validate_graph(None)) == {"missing_start_node"}
    empty = ScenarioGraph.model_validate({"nodes": [], "meta": {}})
    assert issue_codes(validate_graph(empty)) == {"missing_start_node"}

    payload = graph_payload()
    payload["meta"]["start_node_id"] = None
    graph = ScenarioGraph.model_validate(payload)
    assert "missing_start_node" in issue_codes(validate_graph(graph))


def test_validator_reports_unknown_start_node() -> None:
    payload = graph_payload()
    payload["meta"]["start_node_id"] = "ghost"
    issues = validate_graph(ScenarioGraph.model_validate(payload))
    assert issue_codes(issues) == {"start_node_not_found"}
    assert issues[0].node_id == "ghost"


def test_validator_reports_duplicate_node_ids() -> None:
    payload = graph_payload()
    payload["nodes"].append(dict(payload["nodes"][1]))
    issues = validate_graph(ScenarioGraph.model_validate(payload))
    duplicate = [issue for issue in issues if issue.code == "duplicate_node_id"]
    assert duplicate
    assert duplicate[0].node_id == "price"


def test_validator_reports_duplicate_edge_ids() -> None:
    payload = graph_payload()
    payload["edges"].append(dict(payload["edges"][0], id="e-price", target="human"))
    issues = validate_graph(ScenarioGraph.model_validate(payload))
    assert "duplicate_edge_id" in issue_codes(issues)


def test_validator_reports_broken_edge() -> None:
    payload = graph_payload()
    payload["edges"].append({"id": "e-broken", "source": "start", "target": "ghost"})
    issues = validate_graph(ScenarioGraph.model_validate(payload))
    broken = [issue for issue in issues if issue.code == "broken_edge"]
    assert broken
    assert broken[0].edge_id == "e-broken"


def test_validator_reports_empty_text() -> None:
    payload = graph_payload()
    payload["nodes"][1]["text"] = "   "
    issues = validate_graph(ScenarioGraph.model_validate(payload))
    empty = [issue for issue in issues if issue.code == "empty_text"]
    assert empty
    assert empty[0].node_id == "price"


def test_validator_reports_button_without_branch() -> None:
    payload = graph_payload()
    payload["nodes"][0]["buttons"].append({"id": "other", "label": "Другое"})
    issues = validate_graph(ScenarioGraph.model_validate(payload))
    branchless = [issue for issue in issues if issue.code == "button_without_branch"]
    assert len(branchless) == 1
    assert branchless[0].node_id == "start"
    assert "Другое" in branchless[0].message


def test_validator_reports_duplicate_button_ids() -> None:
    payload = graph_payload()
    payload["nodes"][0]["buttons"].append({"id": "price", "label": "Дубликат"})
    issues = validate_graph(ScenarioGraph.model_validate(payload))
    assert "duplicate_button_id" in issue_codes(issues)


def test_validator_reports_unreachable_node() -> None:
    payload = graph_payload()
    payload["nodes"].append(
        {
            "id": "orphan",
            "type": "message",
            "text": "Никто сюда не придёт.",
            "buttons": [],
            "action": {"kind": "none"},
            "position": {"x": 0, "y": 300},
        }
    )
    issues = validate_graph(ScenarioGraph.model_validate(payload))
    unreachable = [issue for issue in issues if issue.code == "unreachable_node"]
    assert [issue.node_id for issue in unreachable] == ["orphan"]


def test_validator_reports_invalid_fallback_node() -> None:
    payload = graph_payload()
    payload["meta"]["fallback_node_id"] = "ghost-fallback"
    issues = validate_graph(ScenarioGraph.model_validate(payload))
    fallback = [issue for issue in issues if issue.code == "invalid_fallback_node"]
    assert fallback
    assert fallback[0].node_id == "ghost-fallback"


# --- API: CRUD ---


async def setup_workspace(client: AsyncClient, superadmin: dict) -> tuple[dict, dict]:
    workspace = await create_workspace(client, superadmin["token"], "Сценарии")
    assistant = await create_assistant(
        client, superadmin["token"], workspace["id"], name="Бот со сценариями"
    )
    return workspace, assistant


async def create_scenario(
    client: AsyncClient, token: str, workspace_id: str, name: str = "Приветствие"
) -> dict:
    response = await client.post(
        f"/api/v1/workspaces/{workspace_id}/scenarios",
        json={"name": name},
        headers=auth_headers(token),
    )
    assert response.status_code == 201, response.text
    return response.json()


async def patch_graph(
    client: AsyncClient, token: str, workspace_id: str, scenario_id: str, graph: dict
):
    response = await client.patch(
        f"/api/v1/workspaces/{workspace_id}/scenarios/{scenario_id}",
        json={"graph": graph},
        headers=auth_headers(token),
    )
    assert response.status_code == 200, response.text
    return response.json()


async def publish(client: AsyncClient, token: str, workspace_id: str, scenario_id: str):
    return await client.post(
        f"/api/v1/workspaces/{workspace_id}/scenarios/{scenario_id}/publish",
        headers=auth_headers(token),
    )


async def create_published_scenario(
    client: AsyncClient, token: str, workspace_id: str, name: str
) -> dict:
    scenario = await create_scenario(client, token, workspace_id, name)
    await patch_graph(client, token, workspace_id, scenario["id"], graph_payload())
    response = await publish(client, token, workspace_id, scenario["id"])
    assert response.status_code == 200, response.text
    return response.json()


async def test_scenario_crud(client: AsyncClient, superadmin: dict) -> None:
    workspace, _ = await setup_workspace(client, superadmin)
    base = f"/api/v1/workspaces/{workspace['id']}/scenarios"

    created = await create_scenario(client, superadmin["token"], workspace["id"])
    assert created["name"] == "Приветствие"
    assert created["status"] == "draft"
    assert created["current_version"] == 0
    assert created["draft_graph"] is None
    assert {issue["code"] for issue in created["validation"]} == {"missing_start_node"}

    detail = await client.get(f"{base}/{created['id']}", headers=auth_headers(superadmin["token"]))
    assert detail.status_code == 200
    assert detail.json()["id"] == created["id"]

    renamed = await client.patch(
        f"{base}/{created['id']}",
        json={"name": "Новое имя", "priority": 5},
        headers=auth_headers(superadmin["token"]),
    )
    assert renamed.status_code == 200
    assert renamed.json()["name"] == "Новое имя"
    assert renamed.json()["priority"] == 5

    listing = await client.get(base, headers=auth_headers(superadmin["token"]))
    assert [item["id"] for item in listing.json()] == [created["id"]]

    published_filter = await client.get(
        base, params={"status": "published"}, headers=auth_headers(superadmin["token"])
    )
    assert published_filter.json() == []

    deleted = await client.delete(
        f"{base}/{created['id']}", headers=auth_headers(superadmin["token"])
    )
    assert deleted.status_code == 204
    missing = await client.get(f"{base}/{created['id']}", headers=auth_headers(superadmin["token"]))
    assert missing.status_code == 404


async def test_draft_saves_with_warnings(client: AsyncClient, superadmin: dict) -> None:
    workspace, _ = await setup_workspace(client, superadmin)
    scenario = await create_scenario(client, superadmin["token"], workspace["id"])

    broken = graph_payload()
    broken["nodes"][1]["text"] = ""
    saved = await patch_graph(client, superadmin["token"], workspace["id"], scenario["id"], broken)
    assert saved["draft_graph"]["nodes"][1]["text"] == ""
    assert "empty_text" in {issue["code"] for issue in saved["validation"]}

    blocked = await publish(client, superadmin["token"], workspace["id"], scenario["id"])
    assert blocked.status_code == 409
    error = blocked.json()["error"]
    assert error["code"] == "scenario_invalid"
    codes = {issue["code"] for issue in error["details"]}
    assert "empty_text" in codes
    assert all("message" in issue and "node_id" in issue for issue in error["details"])

    detail = await client.get(
        f"/api/v1/workspaces/{workspace['id']}/scenarios/{scenario['id']}",
        headers=auth_headers(superadmin["token"]),
    )
    assert detail.json()["status"] == "draft"
    assert detail.json()["current_version"] == 0

    versions = await client.get(
        f"/api/v1/workspaces/{workspace['id']}/scenarios/{scenario['id']}/versions",
        headers=auth_headers(superadmin["token"]),
    )
    assert versions.json() == []


async def test_publish_creates_immutable_version_and_rollback(
    client: AsyncClient, superadmin: dict
) -> None:
    workspace, _ = await setup_workspace(client, superadmin)
    scenario = await create_scenario(client, superadmin["token"], workspace["id"])

    await patch_graph(client, superadmin["token"], workspace["id"], scenario["id"], graph_payload())
    first = await publish(client, superadmin["token"], workspace["id"], scenario["id"])
    assert first.status_code == 200, first.text
    body = first.json()
    assert body["status"] == "published"
    assert body["current_version"] == 1
    assert len(body["active_graph"]["nodes"]) == 3
    assert body["validation"] == []

    changed = graph_payload()
    changed["nodes"][1]["text"] = "Цена — 2000 ₽."
    await patch_graph(client, superadmin["token"], workspace["id"], scenario["id"], changed)
    second = await publish(client, superadmin["token"], workspace["id"], scenario["id"])
    assert second.status_code == 200, second.text
    assert second.json()["current_version"] == 2

    versions = await client.get(
        f"/api/v1/workspaces/{workspace['id']}/scenarios/{scenario['id']}/versions",
        headers=auth_headers(superadmin["token"]),
    )
    numbers = [version["version_number"] for version in versions.json()]
    assert numbers == [2, 1]
    assert versions.json()[1]["graph"]["nodes"][1]["text"] == "Цена — 1000 ₽."

    rolled_back = await client.post(
        f"/api/v1/workspaces/{workspace['id']}/scenarios/{scenario['id']}/versions/1/rollback",
        headers=auth_headers(superadmin["token"]),
    )
    assert rolled_back.status_code == 200, rolled_back.text
    assert rolled_back.json()["current_version"] == 1
    assert rolled_back.json()["active_graph"]["nodes"][1]["text"] == "Цена — 1000 ₽."

    unknown = await client.post(
        f"/api/v1/workspaces/{workspace['id']}/scenarios/{scenario['id']}/versions/99/rollback",
        headers=auth_headers(superadmin["token"]),
    )
    assert unknown.status_code == 404


async def test_activation_and_priority_order(client: AsyncClient, superadmin: dict) -> None:
    workspace, assistant = await setup_workspace(client, superadmin)
    first = await create_published_scenario(
        client, superadmin["token"], workspace["id"], "Приветствие"
    )
    second = await create_published_scenario(client, superadmin["token"], workspace["id"], "Скидка")
    draft = await create_scenario(client, superadmin["token"], workspace["id"], "Черновик")
    base = f"/api/v1/workspaces/{workspace['id']}/assistants/{assistant['id']}/scenarios"

    draft_activation = await client.post(
        f"{base}/{draft['id']}", headers=auth_headers(superadmin["token"])
    )
    assert draft_activation.status_code == 409
    assert draft_activation.json()["error"]["code"] == "scenario_not_published"

    first_activation = await client.post(
        f"{base}/{first['id']}", headers=auth_headers(superadmin["token"])
    )
    assert first_activation.status_code == 201, first_activation.text
    assert first_activation.json()["position"] == 0
    assert first_activation.json()["is_enabled"] is True

    second_activation = await client.post(
        f"{base}/{second['id']}", headers=auth_headers(superadmin["token"])
    )
    assert second_activation.status_code == 201, second_activation.text
    assert second_activation.json()["position"] == 1

    listing = await client.get(base, headers=auth_headers(superadmin["token"]))
    assert [item["scenario_name"] for item in listing.json()] == ["Приветствие", "Скидка"]

    reordered = await client.put(
        f"{base}/order",
        json={"scenario_ids": [second["id"], first["id"]]},
        headers=auth_headers(superadmin["token"]),
    )
    assert reordered.status_code == 200, reordered.text
    assert [item["scenario_name"] for item in reordered.json()] == ["Скидка", "Приветствие"]
    assert [item["position"] for item in reordered.json()] == [0, 1]

    mismatch = await client.put(
        f"{base}/order",
        json={"scenario_ids": [second["id"]]},
        headers=auth_headers(superadmin["token"]),
    )
    assert mismatch.status_code == 400
    assert mismatch.json()["error"]["code"] == "activation_order_mismatch"

    disabled = await client.patch(
        f"{base}/{first['id']}",
        json={"is_enabled": False},
        headers=auth_headers(superadmin["token"]),
    )
    assert disabled.status_code == 200
    assert disabled.json()["is_enabled"] is False

    listing = await client.get(base, headers=auth_headers(superadmin["token"]))
    assert {item["scenario_id"]: item["is_enabled"] for item in listing.json()} == {
        first["id"]: False,
        second["id"]: True,
    }


async def test_versions_pagination(client: AsyncClient, superadmin: dict) -> None:
    workspace, _ = await setup_workspace(client, superadmin)
    scenario = await create_scenario(client, superadmin["token"], workspace["id"])
    await patch_graph(client, superadmin["token"], workspace["id"], scenario["id"], graph_payload())
    first = await publish(client, superadmin["token"], workspace["id"], scenario["id"])
    assert first.status_code == 200, first.text

    changed = graph_payload()
    changed["nodes"][1]["text"] = "Цена — 2000 ₽."
    await patch_graph(client, superadmin["token"], workspace["id"], scenario["id"], changed)
    second = await publish(client, superadmin["token"], workspace["id"], scenario["id"])
    assert second.status_code == 200, second.text

    base = f"/api/v1/workspaces/{workspace['id']}/scenarios/{scenario['id']}/versions"
    page = await client.get(
        base, params={"page": 1, "page_size": 1}, headers=auth_headers(superadmin["token"])
    )
    assert page.status_code == 200, page.text
    assert [item["version_number"] for item in page.json()] == [2]

    next_page = await client.get(
        base, params={"page": 2, "page_size": 1}, headers=auth_headers(superadmin["token"])
    )
    assert [item["version_number"] for item in next_page.json()] == [1]

    too_big = await client.get(
        base, params={"page_size": 201}, headers=auth_headers(superadmin["token"])
    )
    assert too_big.status_code == 422


async def test_assistant_scenarios_pagination(client: AsyncClient, superadmin: dict) -> None:
    workspace, assistant = await setup_workspace(client, superadmin)
    first = await create_published_scenario(
        client, superadmin["token"], workspace["id"], "Приветствие"
    )
    second = await create_published_scenario(client, superadmin["token"], workspace["id"], "Скидка")
    base = f"/api/v1/workspaces/{workspace['id']}/assistants/{assistant['id']}/scenarios"
    for scenario in (first, second):
        activated = await client.post(
            f"{base}/{scenario['id']}", headers=auth_headers(superadmin["token"])
        )
        assert activated.status_code == 201, activated.text

    page = await client.get(
        base, params={"page": 1, "page_size": 1}, headers=auth_headers(superadmin["token"])
    )
    assert page.status_code == 200, page.text
    assert [item["scenario_id"] for item in page.json()] == [first["id"]]

    next_page = await client.get(
        base, params={"page": 2, "page_size": 1}, headers=auth_headers(superadmin["token"])
    )
    assert [item["scenario_id"] for item in next_page.json()] == [second["id"]]

    too_big = await client.get(
        base, params={"page_size": 201}, headers=auth_headers(superadmin["token"])
    )
    assert too_big.status_code == 422


async def test_operator_reads_but_cannot_mutate(client: AsyncClient, superadmin: dict) -> None:
    editor = await register_and_login(client, email="scenarios-editor@example.com")
    workspace, assistant = await setup_workspace(client, superadmin)
    await add_member(
        client,
        owner_token=superadmin["token"],
        workspace_id=workspace["id"],
        user=editor,
        role="editor",
    )
    scenario = await create_published_scenario(
        client, superadmin["token"], workspace["id"], "Приветствие"
    )
    base = f"/api/v1/workspaces/{workspace['id']}/scenarios"

    assert (await client.get(base, headers=auth_headers(editor["token"]))).status_code == 200
    assert (
        await client.get(f"{base}/{scenario['id']}", headers=auth_headers(editor["token"]))
    ).status_code == 200
    assert (
        await client.get(f"{base}/{scenario['id']}/versions", headers=auth_headers(editor["token"]))
    ).status_code == 200

    denied_create = await client.post(
        base, json={"name": "Нельзя"}, headers=auth_headers(editor["token"])
    )
    assert denied_create.status_code == 403
    denied_patch = await client.patch(
        f"{base}/{scenario['id']}",
        json={"name": "Нельзя"},
        headers=auth_headers(editor["token"]),
    )
    assert denied_patch.status_code == 403
    denied_publish = await publish(client, editor["token"], workspace["id"], scenario["id"])
    assert denied_publish.status_code == 403
    denied_delete = await client.delete(
        f"{base}/{scenario['id']}", headers=auth_headers(editor["token"])
    )
    assert denied_delete.status_code == 403
    denied_activation = await client.post(
        f"/api/v1/workspaces/{workspace['id']}/assistants/{assistant['id']}"
        f"/scenarios/{scenario['id']}",
        headers=auth_headers(editor["token"]),
    )
    assert denied_activation.status_code == 403

    detail = await client.get(f"{base}/{scenario['id']}", headers=auth_headers(editor["token"]))
    assert detail.json()["name"] == "Приветствие"


async def test_scenarios_are_isolated_between_workspaces(
    client: AsyncClient, superadmin: dict
) -> None:
    first_workspace, assistant = await setup_workspace(client, superadmin)
    second_workspace = await create_workspace(client, superadmin["token"], "Другой проект")
    scenario = await create_published_scenario(
        client, superadmin["token"], first_workspace["id"], "Приветствие"
    )

    listing = await client.get(
        f"/api/v1/workspaces/{second_workspace['id']}/scenarios",
        headers=auth_headers(superadmin["token"]),
    )
    assert listing.json() == []

    foreign = await client.get(
        f"/api/v1/workspaces/{second_workspace['id']}/scenarios/{scenario['id']}",
        headers=auth_headers(superadmin["token"]),
    )
    assert foreign.status_code == 404

    foreign_publish = await publish(
        client, superadmin["token"], second_workspace["id"], scenario["id"]
    )
    assert foreign_publish.status_code == 404

    foreign_activation = await client.post(
        f"/api/v1/workspaces/{second_workspace['id']}/assistants/{assistant['id']}"
        f"/scenarios/{scenario['id']}",
        headers=auth_headers(superadmin["token"]),
    )
    assert foreign_activation.status_code == 404

    unknown_assistant = await client.get(
        f"/api/v1/workspaces/{first_workspace['id']}/assistants/{uuid4()}/scenarios",
        headers=auth_headers(superadmin["token"]),
    )
    assert unknown_assistant.status_code == 404
