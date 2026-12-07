"""Ключ API ассистента: показ значения один раз, маска в списке, отзыв и перевыпуск."""

import hashlib

import pytest
from httpx import AsyncClient
from sqlalchemy import select

from app.core.config import get_settings
from app.modules.public_api.models import ApiKey
from tests.conftest import (
    add_member,
    auth_headers,
    create_api_key,
    create_assistant,
    create_workspace,
    register_and_login,
)


@pytest.fixture(autouse=True)
def public_api_env(monkeypatch) -> None:
    monkeypatch.setenv("OPENCODE_GO_BASE_URL", "https://llm.test/v1")
    monkeypatch.setenv("OPENCODE_GO_API_KEY", "global-key")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


async def setup_assistant(client: AsyncClient, superadmin: dict, name: str = "Ключи") -> tuple:
    workspace = await create_workspace(client, superadmin["token"], name)
    assistant = await create_assistant(client, superadmin["token"], workspace["id"])
    return workspace, assistant


def query_payload(assistant_id: str, message: str = "Сколько идёт доставка?") -> dict:
    return {
        "assistant_id": assistant_id,
        "message": message,
        "external_user_id": "avito-user-1",
        "channel": "api",
    }


async def test_key_value_is_shown_once_and_masked_in_list(
    client: AsyncClient, superadmin: dict, session_factory
) -> None:
    workspace, assistant = await setup_assistant(client, superadmin)

    created = await create_api_key(client, superadmin["token"], workspace["id"], assistant["id"])

    assert created["key"].startswith("ast_")
    assert created["is_active"] is True
    assert created["masked"] == f"{created['prefix']}…{created['last4']}"
    assert created["masked"] != created["key"]

    async with session_factory() as session:
        stored = await session.scalar(select(ApiKey))
    assert stored is not None
    assert stored.key_hash == hashlib.sha256(created["key"].encode("utf-8")).hexdigest()
    assert stored.key_hash != created["key"]

    listed = await client.get(
        f"/api/v1/workspaces/{workspace['id']}/assistants/{assistant['id']}/api-keys",
        headers=auth_headers(superadmin["token"]),
    )
    assert listed.status_code == 200, listed.text
    [item] = listed.json()
    assert "key" not in item
    assert item["masked"] == created["masked"]
    assert item["last_used_at"] is None

    await client.post(
        "/api/v1/public/assistant/query",
        json=query_payload(assistant["id"]),
        headers={"Authorization": f"Bearer {created['key']}"},
    )
    used = await client.get(
        f"/api/v1/workspaces/{workspace['id']}/assistants/{assistant['id']}/api-keys",
        headers=auth_headers(superadmin["token"]),
    )
    assert used.json()[0]["last_used_at"] is not None


async def test_second_key_requires_rotation_and_old_key_stops_working(
    client: AsyncClient, superadmin: dict
) -> None:
    workspace, assistant = await setup_assistant(client, superadmin)
    first = await create_api_key(client, superadmin["token"], workspace["id"], assistant["id"])
    base_path = f"/api/v1/workspaces/{workspace['id']}/assistants/{assistant['id']}/api-keys"

    second = await client.post(base_path, headers=auth_headers(superadmin["token"]))
    assert second.status_code == 409, second.text

    rotated = await client.post(f"{base_path}/rotate", headers=auth_headers(superadmin["token"]))
    assert rotated.status_code == 201, rotated.text
    rotated_key = rotated.json()["key"]
    assert rotated_key != first["key"]

    old_key_query = await client.post(
        "/api/v1/public/assistant/query",
        json=query_payload(assistant["id"]),
        headers={"Authorization": f"Bearer {first['key']}"},
    )
    assert old_key_query.status_code == 401
    assert old_key_query.json()["error"]["code"] == "unauthenticated"

    fresh_key_query = await client.post(
        "/api/v1/public/assistant/query",
        json=query_payload(assistant["id"]),
        headers={"Authorization": f"Bearer {rotated_key}"},
    )
    assert fresh_key_query.status_code == 200, fresh_key_query.text


async def test_revoked_and_unknown_keys_are_rejected(
    client: AsyncClient, superadmin: dict, session_factory
) -> None:
    workspace, assistant = await setup_assistant(client, superadmin)
    created = await create_api_key(client, superadmin["token"], workspace["id"], assistant["id"])
    revoked = await client.post(
        f"/api/v1/workspaces/{workspace['id']}/assistants/{assistant['id']}"
        f"/api-keys/{created['id']}/revoke",
        headers=auth_headers(superadmin["token"]),
    )
    assert revoked.status_code == 200, revoked.text
    assert revoked.json()["is_active"] is False
    assert revoked.json()["revoked_at"] is not None

    response = await client.post(
        "/api/v1/public/assistant/query",
        json=query_payload(assistant["id"]),
        headers={"Authorization": f"Bearer {created['key']}"},
    )
    assert response.status_code == 401

    unknown = await client.post(
        "/api/v1/public/assistant/query",
        json=query_payload(assistant["id"]),
        headers={"Authorization": "Bearer ast_not-a-real-key"},
    )
    assert unknown.status_code == 401

    async with session_factory() as session:
        from app.modules.chat.models import Message

        assert await session.scalar(select(Message)) is None


async def test_key_of_another_assistant_gives_403(client: AsyncClient, superadmin: dict) -> None:
    workspace, assistant = await setup_assistant(client, superadmin)
    other = await create_assistant(
        client, superadmin["token"], workspace["id"], name="Второй ассистент"
    )
    created = await create_api_key(client, superadmin["token"], workspace["id"], assistant["id"])

    response = await client.post(
        "/api/v1/public/assistant/query",
        json=query_payload(other["id"]),
        headers={"Authorization": f"Bearer {created['key']}"},
    )
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "forbidden"


async def test_editor_cannot_manage_api_key(client: AsyncClient, superadmin: dict) -> None:
    workspace, assistant = await setup_assistant(client, superadmin)
    editor = await register_and_login(client, email="keys-editor@example.com")
    await add_member(
        client,
        owner_token=superadmin["token"],
        workspace_id=workspace["id"],
        user=editor,
        role="editor",
    )
    response = await client.post(
        f"/api/v1/workspaces/{workspace['id']}/assistants/{assistant['id']}/api-keys",
        headers=auth_headers(editor["token"]),
    )
    assert response.status_code == 403
