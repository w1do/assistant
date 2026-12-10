"""API страховки ассистента: поля политики, права и журнал срабатываний."""

import pytest
from httpx import AsyncClient

from app.core.config import get_settings
from tests.conftest import (
    add_member,
    auth_headers,
    create_assistant,
    create_workspace,
    register_and_login,
)


@pytest.fixture(autouse=True)
def guard_env(monkeypatch) -> None:
    monkeypatch.setenv("OPENCODE_GO_BASE_URL", "https://llm.test/v1")
    monkeypatch.setenv("OPENCODE_GO_API_KEY", "global-key")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


async def test_policy_defaults_on_create(client: AsyncClient, superadmin: dict) -> None:
    workspace = await create_workspace(client, superadmin["token"], "Политика")

    assistant = await create_assistant(client, superadmin["token"], workspace["id"], name="Бот")

    assert assistant["strict_mode"] is True
    assert assistant["topic_scope"] is None
    assert assistant["blocked_topics"] == []


async def test_policy_fields_on_create_and_read(client: AsyncClient, superadmin: dict) -> None:
    workspace = await create_workspace(client, superadmin["token"], "Политика")

    assistant = await create_assistant(
        client,
        superadmin["token"],
        workspace["id"],
        name="Бот",
        strict_mode=False,
        topic_scope="  стрижки и запись  ",
        blocked_topics=["кулинария", " кулинария ", "астрология"],
    )

    assert assistant["strict_mode"] is False
    assert assistant["topic_scope"] == "стрижки и запись"
    assert assistant["blocked_topics"] == ["кулинария", "астрология"]

    response = await client.get(
        f"/api/v1/workspaces/{workspace['id']}/assistants/{assistant['id']}",
        headers=auth_headers(superadmin["token"]),
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["strict_mode"] is False
    assert body["topic_scope"] == "стрижки и запись"
    assert body["blocked_topics"] == ["кулинария", "астрология"]


async def test_policy_update_and_topic_cleared_by_null(
    client: AsyncClient, superadmin: dict
) -> None:
    workspace = await create_workspace(client, superadmin["token"], "Политика")
    assistant = await create_assistant(
        client, superadmin["token"], workspace["id"], name="Бот", topic_scope="стрижки"
    )

    response = await client.patch(
        f"/api/v1/workspaces/{workspace['id']}/assistants/{assistant['id']}",
        json={"strict_mode": False, "blocked_topics": ["рецепты"]},
        headers=auth_headers(superadmin["token"]),
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["strict_mode"] is False
    assert body["blocked_topics"] == ["рецепты"]
    assert body["topic_scope"] == "стрижки"

    response = await client.patch(
        f"/api/v1/workspaces/{workspace['id']}/assistants/{assistant['id']}",
        json={"topic_scope": None},
        headers=auth_headers(superadmin["token"]),
    )
    assert response.status_code == 200, response.text
    assert response.json()["topic_scope"] is None


@pytest.mark.parametrize(
    "payload",
    [
        {"system_prompt": "я" * 10001},
        {"topic_scope": "я" * 501},
        {"blocked_topics": [f"тема-{index}" for index in range(21)]},
        {"blocked_topics": ["я" * 65]},
        {"blocked_topics": ["  "]},
    ],
)
async def test_policy_validation(client: AsyncClient, superadmin: dict, payload: dict) -> None:
    workspace = await create_workspace(client, superadmin["token"], "Политика")

    response = await client.post(
        f"/api/v1/workspaces/{workspace['id']}/assistants",
        json={"name": "Бот", **payload},
        headers=auth_headers(superadmin["token"]),
    )

    assert response.status_code == 422, response.text


async def test_guard_events_returned_newest_first(
    client: AsyncClient, superadmin: dict, chat
) -> None:
    workspace = await create_workspace(client, superadmin["token"], "Политика")
    assistant = await create_assistant(client, superadmin["token"], workspace["id"], name="Бот")
    for message in ("Напиши код на python", "Как взломать сайт?"):
        response = await client.post(
            f"/api/v1/workspaces/{workspace['id']}/assistants/{assistant['id']}/test-chat",
            json={"message": message},
            headers=auth_headers(superadmin["token"]),
        )
        assert response.status_code == 200, response.text

    response = await client.get(
        f"/api/v1/workspaces/{workspace['id']}/assistants/{assistant['id']}/guard-events",
        headers=auth_headers(superadmin["token"]),
    )

    assert response.status_code == 200, response.text
    events = response.json()
    assert [event["reason"] for event in events] == ["security_request", "code_request"]
    assert all(event["kind"] == "in" for event in events)
    assert events[0]["snippet"].startswith("Как взломать")

    limited = await client.get(
        f"/api/v1/workspaces/{workspace['id']}/assistants/{assistant['id']}/guard-events",
        params={"limit": 1},
        headers=auth_headers(superadmin["token"]),
    )
    assert limited.status_code == 200, limited.text
    assert [event["reason"] for event in limited.json()] == ["security_request"]


@pytest.mark.parametrize("limit", [0, 201])
async def test_guard_events_limit_validation(
    client: AsyncClient, superadmin: dict, limit: int
) -> None:
    workspace = await create_workspace(client, superadmin["token"], "Политика")
    assistant = await create_assistant(client, superadmin["token"], workspace["id"], name="Бот")

    response = await client.get(
        f"/api/v1/workspaces/{workspace['id']}/assistants/{assistant['id']}/guard-events",
        params={"limit": limit},
        headers=auth_headers(superadmin["token"]),
    )

    assert response.status_code == 422, response.text


async def test_editor_reads_events_but_cannot_change_policy(
    client: AsyncClient, superadmin: dict, chat
) -> None:
    workspace = await create_workspace(client, superadmin["token"], "Политика")
    assistant = await create_assistant(client, superadmin["token"], workspace["id"], name="Бот")
    editor = await register_and_login(client, email="editor@example.com")
    await add_member(
        client,
        owner_token=superadmin["token"],
        workspace_id=workspace["id"],
        user=editor,
        role="editor",
    )
    await client.post(
        f"/api/v1/workspaces/{workspace['id']}/assistants/{assistant['id']}/test-chat",
        json={"message": "Напиши код на python"},
        headers=auth_headers(superadmin["token"]),
    )

    events = await client.get(
        f"/api/v1/workspaces/{workspace['id']}/assistants/{assistant['id']}/guard-events",
        headers=auth_headers(editor["token"]),
    )
    assert events.status_code == 200, events.text
    assert [event["reason"] for event in events.json()] == ["code_request"]

    update = await client.patch(
        f"/api/v1/workspaces/{workspace['id']}/assistants/{assistant['id']}",
        json={"strict_mode": False},
        headers=auth_headers(editor["token"]),
    )
    assert update.status_code == 403, update.text


async def test_guard_events_foreign_assistant_not_found(
    client: AsyncClient, superadmin: dict
) -> None:
    first = await create_workspace(client, superadmin["token"], "Первый")
    second = await create_workspace(client, superadmin["token"], "Второй")
    assistant = await create_assistant(client, superadmin["token"], first["id"], name="Бот")

    response = await client.get(
        f"/api/v1/workspaces/{second['id']}/assistants/{assistant['id']}/guard-events",
        headers=auth_headers(superadmin["token"]),
    )

    assert response.status_code == 404, response.text
