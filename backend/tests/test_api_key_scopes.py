"""Scopes ключа API: права на маршруты, их выпуск в панели и миграция 0016."""

import json
import sqlite3
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from httpx import AsyncClient

from app.core.config import get_settings
from app.modules.public_api.keys import key_scopes
from app.modules.public_api.models import ApiKey
from app.modules.public_api.scopes import DEFAULT_API_KEY_SCOPES, normalize_scopes
from tests.conftest import (
    auth_headers,
    create_assistant,
    create_workspace,
)

BACKEND_ROOT = Path(__file__).resolve().parents[1]
PREVIOUS_REVISION = "0015_audit_log"
SCOPES_REVISION = "0016_api_key_scopes"


@pytest.fixture(autouse=True)
def public_api_env(monkeypatch) -> None:
    monkeypatch.setenv("OPENCODE_GO_BASE_URL", "https://llm.test/v1")
    monkeypatch.setenv("OPENCODE_GO_API_KEY", "global-key")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def query_payload(assistant_id: str, message: str = "Сколько идёт доставка?") -> dict:
    return {
        "assistant_id": assistant_id,
        "message": message,
        "external_user_id": "avito-user-1",
        "channel": "api",
    }


async def setup_assistant(client: AsyncClient, superadmin: dict) -> tuple[dict, dict]:
    workspace = await create_workspace(client, superadmin["token"], "Права ключа")
    assistant = await create_assistant(client, superadmin["token"], workspace["id"])
    return workspace, assistant


def keys_url(workspace_id: str, assistant_id: str) -> str:
    return f"/api/v1/workspaces/{workspace_id}/assistants/{assistant_id}/api-keys"


async def issue_key(
    client: AsyncClient,
    superadmin: dict,
    workspace: dict,
    assistant: dict,
    *,
    scopes: list[str] | None = None,
) -> dict:
    url = keys_url(workspace["id"], assistant["id"])
    kwargs = {} if scopes is None else {"json": {"scopes": scopes}}
    response = await client.post(url, headers=auth_headers(superadmin["token"]), **kwargs)
    assert response.status_code == 201, response.text
    return response.json()


def assert_insufficient_scope(response, required_scope: str) -> None:
    assert response.status_code == 403, response.text
    body = response.json()
    assert body["error"]["code"] == "insufficient_scope"
    assert body["error"]["details"] == {"required_scope": required_scope}


def test_normalize_scopes_defaults_dedupes_and_rejects_bad_values() -> None:
    assert normalize_scopes(None) == list(DEFAULT_API_KEY_SCOPES)
    assert normalize_scopes([" tasks ", "query", "tasks"]) == ["tasks", "query"]
    with pytest.raises(ValueError):
        normalize_scopes([])
    with pytest.raises(ValueError):
        normalize_scopes(["query", "admin"])


def test_key_scopes_handles_legacy_and_broken_values() -> None:
    legacy = ApiKey(
        assistant_id=uuid4(), key_hash="legacy", prefix="ast_leg", last4="1234", scopes=None
    )
    assert key_scopes(legacy) == DEFAULT_API_KEY_SCOPES

    empty = ApiKey(
        assistant_id=uuid4(), key_hash="empty", prefix="ast_emp", last4="1234", scopes=[]
    )
    assert key_scopes(empty) == ()

    broken = ApiKey(
        assistant_id=uuid4(),
        key_hash="broken",
        prefix="ast_brk",
        last4="1234",
        scopes=["query", "unknown", 1],
    )
    assert key_scopes(broken) == ("query",)


async def test_default_key_has_all_scopes_and_works_everywhere(
    client: AsyncClient, superadmin: dict, chat
) -> None:
    workspace, assistant = await setup_assistant(client, superadmin)
    created = await issue_key(client, superadmin, workspace, assistant)

    assert created["scopes"] == list(DEFAULT_API_KEY_SCOPES)
    listed = await client.get(
        keys_url(workspace["id"], assistant["id"]), headers=auth_headers(superadmin["token"])
    )
    assert listed.status_code == 200, listed.text
    assert listed.json()[0]["scopes"] == list(DEFAULT_API_KEY_SCOPES)

    headers = {"Authorization": f"Bearer {created['key']}"}
    query = await client.post(
        "/api/v1/public/assistant/query",
        json=query_payload(assistant["id"]),
        headers=headers,
    )
    assert query.status_code == 200, query.text

    accepted = await client.post(
        "/api/v1/public/assistant/tasks",
        json=query_payload(assistant["id"]),
        headers=headers,
    )
    assert accepted.status_code == 202, accepted.text

    status = await client.get(
        f"/api/v1/public/assistant/tasks/{accepted.json()['task_id']}",
        headers=headers,
    )
    assert status.status_code == 200, status.text


async def test_query_scope_allows_query_and_denies_other_routes(
    client: AsyncClient, superadmin: dict, chat
) -> None:
    workspace, assistant = await setup_assistant(client, superadmin)
    created = await issue_key(client, superadmin, workspace, assistant, scopes=["query"])
    headers = {"Authorization": f"Bearer {created['key']}"}

    query = await client.post(
        "/api/v1/public/assistant/query",
        json=query_payload(assistant["id"]),
        headers=headers,
    )
    assert query.status_code == 200, query.text

    denied_tasks = await client.post(
        "/api/v1/public/assistant/tasks",
        json=query_payload(assistant["id"]),
        headers=headers,
    )
    assert_insufficient_scope(denied_tasks, "tasks")

    denied_status = await client.get(
        f"/api/v1/public/assistant/tasks/{uuid4()}",
        headers=headers,
    )
    assert_insufficient_scope(denied_status, "task_status")


async def test_task_scopes_allow_tasks_and_status_without_query(
    client: AsyncClient, superadmin: dict, chat
) -> None:
    workspace, assistant = await setup_assistant(client, superadmin)
    created = await issue_key(
        client, superadmin, workspace, assistant, scopes=["tasks", "task_status"]
    )
    headers = {"Authorization": f"Bearer {created['key']}"}

    denied_query = await client.post(
        "/api/v1/public/assistant/query",
        json=query_payload(assistant["id"]),
        headers=headers,
    )
    assert_insufficient_scope(denied_query, "query")

    accepted = await client.post(
        "/api/v1/public/assistant/tasks",
        json=query_payload(assistant["id"]),
        headers=headers,
    )
    assert accepted.status_code == 202, accepted.text

    status = await client.get(
        f"/api/v1/public/assistant/tasks/{accepted.json()['task_id']}",
        headers=headers,
    )
    assert status.status_code == 200, status.text
    assert status.json()["task_id"] == accepted.json()["task_id"]


async def test_create_and_rotate_validate_scopes(client: AsyncClient, superadmin: dict) -> None:
    workspace, assistant = await setup_assistant(client, superadmin)
    url = keys_url(workspace["id"], assistant["id"])
    headers = auth_headers(superadmin["token"])

    unknown = await client.post(url, headers=headers, json={"scopes": ["admin"]})
    assert unknown.status_code == 422, unknown.text
    assert unknown.json()["error"]["code"] == "validation_failed"

    empty = await client.post(url, headers=headers, json={"scopes": []})
    assert empty.status_code == 422, empty.text
    assert empty.json()["error"]["code"] == "validation_failed"

    listed = await client.get(url, headers=headers)
    assert listed.status_code == 200, listed.text
    assert listed.json() == []

    created = await issue_key(
        client, superadmin, workspace, assistant, scopes=["tasks", "query", "tasks"]
    )
    assert created["scopes"] == ["tasks", "query"]

    bad_rotate = await client.post(f"{url}/rotate", headers=headers, json={"scopes": ["admin"]})
    assert bad_rotate.status_code == 422, bad_rotate.text

    empty_rotate = await client.post(f"{url}/rotate", headers=headers, json={"scopes": []})
    assert empty_rotate.status_code == 422, empty_rotate.text

    listed = await client.get(url, headers=headers)
    assert [item["scopes"] for item in listed.json() if item["is_active"]] == [["tasks", "query"]]


async def test_rotate_keeps_scopes_without_body_and_updates_with_body(
    client: AsyncClient, superadmin: dict
) -> None:
    workspace, assistant = await setup_assistant(client, superadmin)
    url = keys_url(workspace["id"], assistant["id"])
    headers = auth_headers(superadmin["token"])
    created = await issue_key(client, superadmin, workspace, assistant, scopes=["query", "tasks"])

    rotated = await client.post(f"{url}/rotate", headers=headers)
    assert rotated.status_code == 201, rotated.text
    assert rotated.json()["scopes"] == ["query", "tasks"]
    assert rotated.json()["key"] != created["key"]

    changed = await client.post(f"{url}/rotate", headers=headers, json={"scopes": ["modules"]})
    assert changed.status_code == 201, changed.text
    assert changed.json()["scopes"] == ["modules"]

    again = await client.post(f"{url}/rotate", headers=headers)
    assert again.status_code == 201, again.text
    assert again.json()["scopes"] == ["modules"]

    listed = await client.get(url, headers=headers)
    assert [item["scopes"] for item in listed.json() if item["is_active"]] == [["modules"]]


def alembic_config(database_url: str) -> Config:
    config = Config(str(BACKEND_ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_ROOT / "alembic"))
    return config


def connect(db_path: Path) -> sqlite3.Connection:
    return sqlite3.connect(db_path)


def columns(db_path: Path, table: str) -> set[str]:
    connection = connect(db_path)
    try:
        return {row[1] for row in connection.execute(f"PRAGMA table_info({table})")}
    finally:
        connection.close()


def insert_legacy_key(db_path: Path) -> str:
    """Ключ без колонки scopes — схема до 0016."""
    connection = connect(db_path)
    cursor = connection.cursor()
    user_id, workspace_id, assistant_id, key_id = (
        str(uuid4()),
        str(uuid4()),
        str(uuid4()),
        str(uuid4()),
    )
    cursor.execute(
        "INSERT INTO users (id, email, password_hash, full_name, is_superadmin,"
        " is_email_confirmed, is_active, created_at, updated_at)"
        " VALUES (?, ?, 'hash', 'Владелец', 1, 1, 1, datetime('now'), datetime('now'))",
        (user_id, "owner@example.com"),
    )
    cursor.execute(
        "INSERT INTO workspaces (id, name, slug, owner_id, created_at, updated_at)"
        " VALUES (?, 'Аккаунт', 'account', ?, datetime('now'), datetime('now'))",
        (workspace_id, user_id),
    )
    cursor.execute(
        "INSERT INTO assistants (id, workspace_id, name, admin_ids, system_prompt, tone,"
        " language, is_active, webhook_secret, webhook_status, reactivation_enabled,"
        " reactivation_days, created_at, updated_at)"
        " VALUES (?, ?, 'Ассистент', '[]', '', 'neutral', 'auto', 1, 'secret', 'none', 0,"
        " 14, datetime('now'), datetime('now'))",
        (assistant_id, workspace_id),
    )
    cursor.execute(
        "INSERT INTO api_keys (id, assistant_id, key_hash, prefix, last4, is_active,"
        " created_at, updated_at)"
        " VALUES (?, ?, 'legacy-hash', 'ast_legacy', '1234', 1, datetime('now'), datetime('now'))",
        (key_id, assistant_id),
    )
    connection.commit()
    connection.close()
    return key_id


def stored_scopes(db_path: Path, key_id: str) -> list[str]:
    connection = connect(db_path)
    try:
        row = connection.execute("SELECT scopes FROM api_keys WHERE id = ?", (key_id,)).fetchone()
    finally:
        connection.close()
    return json.loads(row[0])


def test_migration_0016_gives_existing_keys_all_scopes(tmp_path, monkeypatch) -> None:
    db_path = tmp_path / "scopes.db"
    database_url = f"sqlite+aiosqlite:///{db_path}"
    monkeypatch.setenv("ALEMBIC_DATABASE_URL", database_url)
    config = alembic_config(database_url)

    command.upgrade(config, PREVIOUS_REVISION)
    key_id = insert_legacy_key(db_path)
    command.upgrade(config, SCOPES_REVISION)

    assert "scopes" in columns(db_path, "api_keys")
    assert stored_scopes(db_path, key_id) == list(DEFAULT_API_KEY_SCOPES)

    command.downgrade(config, PREVIOUS_REVISION)
    assert "scopes" not in columns(db_path, "api_keys")

    command.upgrade(config, SCOPES_REVISION)
    assert stored_scopes(db_path, key_id) == list(DEFAULT_API_KEY_SCOPES)
