"""Ключ API ассистента: показ значения один раз, маска в списке, отзыв и перевыпуск."""

import hashlib
from uuid import UUID

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.core.config import get_settings
from app.modules.public_api import service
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


async def test_api_keys_list_pagination(client: AsyncClient, superadmin: dict) -> None:
    workspace, assistant = await setup_assistant(client, superadmin)
    await create_api_key(client, superadmin["token"], workspace["id"], assistant["id"])
    base = f"/api/v1/workspaces/{workspace['id']}/assistants/{assistant['id']}/api-keys"
    rotated = await client.post(f"{base}/rotate", headers=auth_headers(superadmin["token"]))
    assert rotated.status_code == 201, rotated.text

    first = await client.get(
        base, params={"page": 1, "page_size": 1}, headers=auth_headers(superadmin["token"])
    )
    assert first.status_code == 200, first.text
    assert len(first.json()) == 1

    second = await client.get(
        base, params={"page": 2, "page_size": 1}, headers=auth_headers(superadmin["token"])
    )
    assert len(second.json()) == 1
    assert first.json()[0]["id"] != second.json()[0]["id"]

    too_big = await client.get(
        base, params={"page_size": 201}, headers=auth_headers(superadmin["token"])
    )
    assert too_big.status_code == 422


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


async def test_create_key_race_returns_conflict(
    client: AsyncClient, superadmin: dict, session_factory, monkeypatch
) -> None:
    """Гонка выпуска: проверка не увидела активный ключ, вставку отсекает база — 409."""
    workspace, assistant = await setup_assistant(client, superadmin)
    first = await create_api_key(client, superadmin["token"], workspace["id"], assistant["id"])
    original_issue = service.new_api_key

    def same_key(assistant_id, *, created_by_id=None, scopes=None):
        # Параллельный выпуск уже занял хеш: вставка упирается в уникальность ключа.
        api_key, value = original_issue(assistant_id, created_by_id=created_by_id, scopes=scopes)
        api_key.key_hash = hashlib.sha256(first["key"].encode("utf-8")).hexdigest()
        return api_key, value

    async def no_active_key(session, assistant_id):
        return None

    monkeypatch.setattr(service, "new_api_key", same_key)
    monkeypatch.setattr(service, "_active_key", no_active_key)
    response = await client.post(
        f"/api/v1/workspaces/{workspace['id']}/assistants/{assistant['id']}/api-keys",
        headers=auth_headers(superadmin["token"]),
    )

    assert response.status_code == 409, response.text
    assert response.json()["error"]["code"] == "conflict"
    async with session_factory() as session:
        active = list(
            (
                await session.scalars(
                    select(ApiKey).where(
                        ApiKey.assistant_id == UUID(assistant["id"]), ApiKey.is_active.is_(True)
                    )
                )
            ).all()
        )
    assert len(active) == 1
    assert active[0].key_hash == hashlib.sha256(first["key"].encode("utf-8")).hexdigest()


async def test_rotate_revokes_every_active_key(
    client: AsyncClient, superadmin: dict, session_factory
) -> None:
    """Перевыпуск отзывает все активные ключи; второй активный — только legacy-состояние."""
    workspace, assistant = await setup_assistant(client, superadmin)
    first = await create_api_key(client, superadmin["token"], workspace["id"], assistant["id"])
    async with session_factory() as session:
        session.add(
            ApiKey(
                assistant_id=UUID(assistant["id"]),
                key_hash=hashlib.sha256(b"legacy-key").hexdigest(),
                prefix="ast_legacy",
                last4="acy1",
                is_active=True,
            )
        )
        try:
            await session.commit()
        except IntegrityError:
            # Уникальный индекс уже запрещает второй активный ключ — остаётся один.
            await session.rollback()

    rotated = await client.post(
        f"/api/v1/workspaces/{workspace['id']}/assistants/{assistant['id']}/api-keys/rotate",
        headers=auth_headers(superadmin["token"]),
    )
    assert rotated.status_code == 201, rotated.text

    async with session_factory() as session:
        rows = list(
            (
                await session.scalars(
                    select(ApiKey).where(ApiKey.assistant_id == UUID(assistant["id"]))
                )
            ).all()
        )
    active = [row for row in rows if row.is_active]
    revoked = [row for row in rows if not row.is_active]
    assert len(active) == 1
    assert active[0].key_hash != hashlib.sha256(first["key"].encode("utf-8")).hexdigest()
    assert revoked and all(row.revoked_at is not None for row in revoked)
