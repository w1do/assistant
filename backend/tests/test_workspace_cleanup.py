"""Удаление Workspace: webhook'и, файлы и коллекция Qdrant; документы и роли."""

import asyncio
from pathlib import Path
from uuid import UUID

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import get_settings
from app.modules.assistants.models import Assistant
from app.modules.knowledge.models import Document
from tests.conftest import (
    VALID_BOT_TOKEN,
    add_member,
    auth_headers,
    create_assistant,
    create_workspace,
    register_and_login,
)


@pytest.fixture(autouse=True)
def cleanup_env(monkeypatch) -> None:
    monkeypatch.setenv("TELEGRAM_WEBHOOK_BASE_URL", "https://panel.test")
    monkeypatch.setenv("OPENCODE_GO_BASE_URL", "https://llm.test/v1")
    monkeypatch.setenv("OPENCODE_GO_API_KEY", "global-key")
    get_settings.cache_clear()
    yield


async def upload_txt(
    client: AsyncClient,
    token: str,
    workspace_id: str,
    assistant_id: str,
    name: str = "kb.txt",
    data: bytes = b"Knowledge base content",
):
    return await client.post(
        f"/api/v1/workspaces/{workspace_id}/assistants/{assistant_id}/documents",
        headers=auth_headers(token),
        files=[("files", (name, data, "text/plain"))],
    )


async def test_delete_workspace_cleans_vectors_files_and_webhooks(
    client: AsyncClient,
    superadmin: dict,
    telegram,
    vector_store,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    workspace = await create_workspace(client, superadmin["token"], "Удаляемый")
    assistant = await create_assistant(
        client,
        superadmin["token"],
        workspace["id"],
        name="Помощник",
        bot_token=VALID_BOT_TOKEN,
    )
    uploaded = await upload_txt(client, superadmin["token"], workspace["id"], assistant["id"])
    assert uploaded.status_code == 201, uploaded.text

    detail = await client.get(
        f"/api/v1/workspaces/{workspace['id']}/assistants/{assistant['id']}",
        headers=auth_headers(superadmin["token"]),
    )
    assert detail.json()["documents_count"] == 1
    listing = await client.get(
        f"/api/v1/workspaces/{workspace['id']}/assistants",
        headers=auth_headers(superadmin["token"]),
    )
    assert listing.json()[0]["documents_count"] == 1

    async with session_factory() as session:
        document = await session.get(Document, UUID(uploaded.json()[0]["id"]))
        assert document is not None
        storage_path = Path(document.storage_path)

    deleted = await client.delete(
        f"/api/v1/workspaces/{workspace['id']}",
        params={"confirm": "true"},
        headers=auth_headers(superadmin["token"]),
    )
    assert deleted.status_code == 204

    assert str(UUID(workspace["id"])) in vector_store.deleted_collections
    assert "deleteWebhook" in telegram.methods
    assert not await asyncio.to_thread(storage_path.exists)

    async with session_factory() as session:
        assistants = list((await session.scalars(select(Assistant))).all())
        documents = list((await session.scalars(select(Document))).all())
    assert assistants == []
    assert documents == []


async def test_editor_can_manage_documents_but_not_assistant_settings(
    client: AsyncClient, superadmin: dict
) -> None:
    editor = await register_and_login(client, email="editor-kb@example.com")
    workspace = await create_workspace(client, superadmin["token"], "KB editor")
    assistant = await create_assistant(
        client, superadmin["token"], workspace["id"], name="Помощник"
    )
    await add_member(
        client,
        owner_token=superadmin["token"],
        workspace_id=workspace["id"],
        user=editor,
        role="editor",
    )
    base = f"/api/v1/workspaces/{workspace['id']}/assistants/{assistant['id']}"

    uploaded = await upload_txt(
        client, editor["token"], workspace["id"], assistant["id"], "editor.txt"
    )
    assert uploaded.status_code == 201, uploaded.text
    document_id = uploaded.json()[0]["id"]

    reindexed = await client.post(
        f"{base}/documents/{document_id}/reindex",
        headers=auth_headers(editor["token"]),
    )
    assert reindexed.status_code == 202

    deleted = await client.delete(
        f"{base}/documents/{document_id}", headers=auth_headers(editor["token"])
    )
    assert deleted.status_code == 204

    patched = await client.patch(
        base, json={"name": "Нельзя"}, headers=auth_headers(editor["token"])
    )
    assert patched.status_code == 403
    assert (
        await client.post(f"{base}/activate", headers=auth_headers(editor["token"]))
    ).status_code == 403
    assert (
        await client.post(f"{base}/test-telegram", headers=auth_headers(editor["token"]))
    ).status_code == 403
