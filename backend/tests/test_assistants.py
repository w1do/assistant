"""Ассистенты: CRUD, токен, webhook, дублирование, аватар, RBAC."""

import asyncio
from pathlib import Path
from uuid import UUID, uuid4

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

PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"avatar-payload"


@pytest.fixture(autouse=True)
def webhook_base(monkeypatch) -> None:
    monkeypatch.setenv("TELEGRAM_WEBHOOK_BASE_URL", "https://panel.test")
    get_settings.cache_clear()
    yield


async def _workspace(client: AsyncClient, superadmin: dict) -> dict:
    return await create_workspace(client, superadmin["token"], "Ассистенты")


async def _upload_txt(
    client: AsyncClient, token: str, workspace_id: str, assistant_id: str, name: str
):
    return await client.post(
        f"/api/v1/workspaces/{workspace_id}/assistants/{assistant_id}/documents",
        headers=auth_headers(token),
        files=[("files", (name, b"Knowledge base content", "text/plain"))],
    )


async def test_create_without_token(client: AsyncClient, superadmin: dict) -> None:
    workspace = await _workspace(client, superadmin)
    assistant = await create_assistant(
        client, superadmin["token"], workspace["id"], name="Пустой", system_prompt="Привет"
    )
    assert assistant["name"] == "Пустой"
    assert assistant["system_prompt"] == "Привет"
    assert assistant["tone"] == "neutral"
    assert assistant["language"] == "auto"
    assert assistant["is_active"] is False
    assert assistant["webhook_status"] == "none"
    assert assistant["bot_token_masked"] is None
    assert assistant["reactivation_days"] == 14


async def test_create_with_token_registers_webhook(
    client: AsyncClient,
    superadmin: dict,
    telegram,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    workspace = await _workspace(client, superadmin)
    assistant = await create_assistant(
        client, superadmin["token"], workspace["id"], bot_token=VALID_BOT_TOKEN
    )
    assert assistant["is_active"] is True
    assert assistant["webhook_status"] == "ok"
    assert assistant["bot_username"] == f"bot_{telegram.bot_id_for(VALID_BOT_TOKEN) % 100000}"
    assert assistant["telegram_bot_id"] == telegram.bot_id_for(VALID_BOT_TOKEN)
    assert assistant["bot_token_masked"].startswith("123…")
    assert VALID_BOT_TOKEN not in str(assistant)
    assert telegram.methods == ["getMe", "setWebhook", "getWebhookInfo"]

    set_webhook = telegram.calls[1][1]
    assert set_webhook["url"] == (f"https://panel.test/api/v1/telegram/webhook/{assistant['id']}")
    assert set_webhook["secret_token"]
    assert "message" in set_webhook["allowed_updates"]

    async with session_factory() as session:
        stored = await session.get(Assistant, UUID(assistant["id"]))
    assert stored is not None
    assert stored.bot_token_encrypted != VALID_BOT_TOKEN
    assert VALID_BOT_TOKEN not in (stored.bot_token_encrypted or "")


async def test_create_without_webhook_base_saves_error(
    client: AsyncClient, superadmin: dict, telegram, monkeypatch
) -> None:
    monkeypatch.delenv("TELEGRAM_WEBHOOK_BASE_URL", raising=False)
    get_settings.cache_clear()
    workspace = await _workspace(client, superadmin)
    response = await client.post(
        f"/api/v1/workspaces/{workspace['id']}/assistants",
        json={"name": "Без webhook", "bot_token": VALID_BOT_TOKEN},
        headers=auth_headers(superadmin["token"]),
    )
    assert response.status_code == 201, response.text
    assistant = response.json()
    assert assistant["is_active"] is False
    assert assistant["webhook_status"] == "error"
    assert "TELEGRAM_WEBHOOK_BASE_URL" in assistant["webhook_error"]
    assert telegram.methods == ["getMe"]


async def test_same_bot_conflict(client: AsyncClient, superadmin: dict) -> None:
    workspace = await _workspace(client, superadmin)
    await create_assistant(
        client, superadmin["token"], workspace["id"], name="Первый", bot_token=VALID_BOT_TOKEN
    )
    response = await client.post(
        f"/api/v1/workspaces/{workspace['id']}/assistants",
        json={"name": "Второй", "bot_token": VALID_BOT_TOKEN},
        headers=auth_headers(superadmin["token"]),
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "conflict"


async def test_invalid_bot_token_rejected(client: AsyncClient, superadmin: dict) -> None:
    workspace = await _workspace(client, superadmin)
    response = await client.post(
        f"/api/v1/workspaces/{workspace['id']}/assistants",
        json={"name": "Плохой", "bot_token": "not-a-valid-token"},
        headers=auth_headers(superadmin["token"]),
    )
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "invalid_bot_token"

    listing = await client.get(
        f"/api/v1/workspaces/{workspace['id']}/assistants",
        headers=auth_headers(superadmin["token"]),
    )
    assert listing.json() == []


async def test_update_fields_and_clear_token(
    client: AsyncClient, superadmin: dict, telegram
) -> None:
    workspace = await _workspace(client, superadmin)
    assistant = await create_assistant(
        client, superadmin["token"], workspace["id"], bot_token=VALID_BOT_TOKEN
    )
    url = f"/api/v1/workspaces/{workspace['id']}/assistants/{assistant['id']}"

    patched = await client.patch(
        url,
        json={
            "name": "Новое имя",
            "system_prompt": "Отвечай кратко",
            "tone": "formal",
            "language": "ru",
            "admin_ids": [42, 7, 42],
            "reactivation_enabled": True,
            "reactivation_days": 30,
            "reactivation_text": "Возвращайтесь!",
        },
        headers=auth_headers(superadmin["token"]),
    )
    assert patched.status_code == 200, patched.text
    body = patched.json()
    assert body["name"] == "Новое имя"
    assert body["tone"] == "formal"
    assert body["language"] == "ru"
    assert body["admin_ids"] == [7, 42]
    assert body["reactivation_enabled"] is True
    assert body["reactivation_days"] == 30

    cleared = await client.patch(
        url, json={"bot_token": ""}, headers=auth_headers(superadmin["token"])
    )
    assert cleared.status_code == 200
    assert cleared.json()["bot_token_masked"] is None
    assert cleared.json()["bot_username"] is None
    assert cleared.json()["telegram_bot_id"] is None
    assert cleared.json()["is_active"] is False
    assert "deleteWebhook" in telegram.methods


async def test_duplicate_copies_settings_only(
    client: AsyncClient, superadmin: dict, telegram, session_factory
) -> None:
    workspace = await _workspace(client, superadmin)
    assistant = await create_assistant(
        client,
        superadmin["token"],
        workspace["id"],
        name="Оригинал",
        bot_token=VALID_BOT_TOKEN,
        system_prompt="Промпт",
        tone="friendly",
        admin_ids=[5],
    )
    uploaded = await _upload_txt(
        client, superadmin["token"], workspace["id"], assistant["id"], "original.txt"
    )
    assert uploaded.status_code == 201, uploaded.text
    url = f"/api/v1/workspaces/{workspace['id']}/assistants/{assistant['id']}"
    response = await client.post(f"{url}/duplicate", headers=auth_headers(superadmin["token"]))
    assert response.status_code == 201, response.text
    clone = response.json()
    assert clone["name"] == "Оригинал (копия)"
    assert clone["system_prompt"] == "Промпт"
    assert clone["tone"] == "friendly"
    assert clone["admin_ids"] == [5]
    assert clone["bot_token_masked"] is None
    assert clone["bot_username"] is None
    assert clone["is_active"] is False
    assert clone["avatar_url"] is None

    calls_after_duplicate = len(telegram.calls)
    async with session_factory() as session:
        documents = list((await session.scalars(select(Document))).all())
    assert [str(document.assistant_id) for document in documents] == [assistant["id"]]

    clone_documents = await client.get(
        f"/api/v1/workspaces/{workspace['id']}/assistants/{clone['id']}/documents",
        headers=auth_headers(superadmin["token"]),
    )
    assert clone_documents.status_code == 200
    assert clone_documents.json() == []
    assert len(telegram.calls) == calls_after_duplicate


async def test_activate_and_deactivate(client: AsyncClient, superadmin: dict, telegram) -> None:
    workspace = await _workspace(client, superadmin)
    assistant = await create_assistant(
        client, superadmin["token"], workspace["id"], name="Активация"
    )
    base = f"/api/v1/workspaces/{workspace['id']}/assistants/{assistant['id']}"

    patched = await client.patch(
        base, json={"bot_token": VALID_BOT_TOKEN}, headers=auth_headers(superadmin["token"])
    )
    assert patched.status_code == 200
    assert patched.json()["is_active"] is False

    activated = await client.post(f"{base}/activate", headers=auth_headers(superadmin["token"]))
    assert activated.status_code == 200, activated.text
    assert activated.json()["is_active"] is True
    assert activated.json()["webhook_status"] == "ok"
    assert "setWebhook" in telegram.methods

    deactivated = await client.post(f"{base}/deactivate", headers=auth_headers(superadmin["token"]))
    assert deactivated.status_code == 200
    assert deactivated.json()["is_active"] is False
    assert deactivated.json()["webhook_status"] == "none"
    assert "deleteWebhook" in telegram.methods


async def test_activate_without_token_is_bad_request(client: AsyncClient, superadmin: dict) -> None:
    workspace = await _workspace(client, superadmin)
    assistant = await create_assistant(
        client, superadmin["token"], workspace["id"], name="Без токена"
    )
    response = await client.post(
        f"/api/v1/workspaces/{workspace['id']}/assistants/{assistant['id']}/activate",
        headers=auth_headers(superadmin["token"]),
    )
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "bad_request"


async def test_validate_bot_token(client: AsyncClient, superadmin: dict, telegram) -> None:
    workspace = await _workspace(client, superadmin)
    assistant = await create_assistant(
        client, superadmin["token"], workspace["id"], name="Проверка"
    )
    url = f"/api/v1/workspaces/{workspace['id']}/assistants/{assistant['id']}/validate-token"

    valid = await client.post(
        url, json={"bot_token": VALID_BOT_TOKEN}, headers=auth_headers(superadmin["token"])
    )
    assert valid.status_code == 200
    assert valid.json()["ok"] is True
    assert valid.json()["bot_username"] == f"bot_{telegram.bot_id_for(VALID_BOT_TOKEN) % 100000}"
    assert valid.json()["bot_id"] == telegram.bot_id_for(VALID_BOT_TOKEN)

    invalid = await client.post(
        url, json={"bot_token": "definitely-invalid"}, headers=auth_headers(superadmin["token"])
    )
    assert invalid.status_code == 200
    assert invalid.json()["ok"] is False
    assert invalid.json()["error"]


async def test_avatar_upload_and_serve(client: AsyncClient, superadmin: dict) -> None:
    workspace = await _workspace(client, superadmin)
    assistant = await create_assistant(client, superadmin["token"], workspace["id"], name="Аватар")
    url = f"/api/v1/workspaces/{workspace['id']}/assistants/{assistant['id']}/avatar"

    uploaded = await client.post(
        url,
        headers=auth_headers(superadmin["token"]),
        files={"file": ("avatar.png", PNG_BYTES, "image/png")},
    )
    assert uploaded.status_code == 200, uploaded.text
    avatar_url = uploaded.json()["avatar_url"]
    assert avatar_url.startswith("/media/avatars/")

    served = await client.get(avatar_url)
    assert served.status_code == 200
    assert served.content == PNG_BYTES

    wrong_type = await client.post(
        url,
        headers=auth_headers(superadmin["token"]),
        files={"file": ("avatar.gif", b"GIF89a....", "image/gif")},
    )
    assert wrong_type.status_code == 400
    assert wrong_type.json()["error"]["code"] == "unsupported_file"

    too_large = await client.post(
        url,
        headers=auth_headers(superadmin["token"]),
        files={
            "file": (
                "big.png",
                b"\x89PNG\r\n\x1a\n" + b"0" * (2 * 1024 * 1024 + 1),
                "image/png",
            )
        },
    )
    assert too_large.status_code == 400
    assert too_large.json()["error"]["code"] == "file_too_large"


async def test_delete_assistant_requires_confirm(
    client: AsyncClient,
    superadmin: dict,
    telegram,
    vector_store,
    session_factory,
) -> None:
    workspace = await _workspace(client, superadmin)
    assistant = await create_assistant(
        client, superadmin["token"], workspace["id"], bot_token=VALID_BOT_TOKEN
    )
    uploaded = await _upload_txt(
        client, superadmin["token"], workspace["id"], assistant["id"], "to-delete.txt"
    )
    assert uploaded.status_code == 201, uploaded.text
    async with session_factory() as session:
        stored_document = await session.get(Document, UUID(uploaded.json()[0]["id"]))
        assert stored_document is not None
        storage_path = stored_document.storage_path
    url = f"/api/v1/workspaces/{workspace['id']}/assistants/{assistant['id']}"

    no_confirm = await client.delete(url, headers=auth_headers(superadmin["token"]))
    assert no_confirm.status_code == 400

    deleted = await client.delete(
        url, params={"confirm": "true"}, headers=auth_headers(superadmin["token"])
    )
    assert deleted.status_code == 204
    assert "deleteWebhook" in telegram.methods
    assert (str(UUID(workspace["id"])), assistant["id"]) in [
        (str(UUID(ws)), str(UUID(aid))) for ws, aid in vector_store.deleted_assistants
    ]

    missing = await client.get(url, headers=auth_headers(superadmin["token"]))
    assert missing.status_code == 404

    async with session_factory() as session:
        assert await session.get(Assistant, UUID(assistant["id"])) is None
        assert list((await session.scalars(select(Document))).all()) == []
    assert not await asyncio.to_thread(Path(storage_path).exists)


async def test_editor_can_read_but_not_manage(client: AsyncClient, superadmin: dict) -> None:
    editor = await register_and_login(client, email="assistant-editor@example.com")
    workspace = await _workspace(client, superadmin)
    await add_member(
        client,
        owner_token=superadmin["token"],
        workspace_id=workspace["id"],
        user=editor,
        role="editor",
    )
    assistant = await create_assistant(client, superadmin["token"], workspace["id"], name="Чтение")
    base = f"/api/v1/workspaces/{workspace['id']}/assistants"

    listed = await client.get(base, headers=auth_headers(editor["token"]))
    assert listed.status_code == 200
    assert [item["id"] for item in listed.json()] == [assistant["id"]]

    single = await client.get(f"{base}/{assistant['id']}", headers=auth_headers(editor["token"]))
    assert single.status_code == 200

    denied_create = await client.post(
        base, json={"name": "Нельзя"}, headers=auth_headers(editor["token"])
    )
    assert denied_create.status_code == 403
    denied_patch = await client.patch(
        f"{base}/{assistant['id']}",
        json={"name": "Нельзя"},
        headers=auth_headers(editor["token"]),
    )
    assert denied_patch.status_code == 403
    denied_delete = await client.delete(
        f"{base}/{assistant['id']}", headers=auth_headers(editor["token"])
    )
    assert denied_delete.status_code == 403


async def test_non_member_and_unknown_assistant(client: AsyncClient, superadmin: dict) -> None:
    outsider = await register_and_login(client, email="assistant-outsider@example.com")
    workspace = await _workspace(client, superadmin)
    base = f"/api/v1/workspaces/{workspace['id']}/assistants"

    forbidden = await client.get(base, headers=auth_headers(outsider["token"]))
    assert forbidden.status_code == 403

    missing = await client.get(f"{base}/{uuid4()}", headers=auth_headers(superadmin["token"]))
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "not_found"
