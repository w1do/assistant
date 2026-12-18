"""Workspace: создание, настройки, роли, участники и приглашения."""

from datetime import timedelta
from uuid import UUID, uuid4

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.errors import EmailNotConfirmedError
from app.core.security import create_access_token
from app.modules.users import repository as users_repository
from app.modules.workspaces.actions.accept_invite_action import AcceptInviteAction
from app.modules.workspaces.models import Invite, Workspace
from app.shared.time import utcnow
from tests.conftest import (
    DEFAULT_PASSWORD,
    accept_invite,
    add_member,
    auth_headers,
    create_workspace,
    extract_token_from_link,
    invite_member,
    register_and_login,
    register_user,
)


async def test_create_workspace_makes_creator_owner(client: AsyncClient, superadmin: dict) -> None:
    response = await client.post(
        "/api/v1/workspaces",
        json={"name": "Мой проект"},
        headers=auth_headers(superadmin["token"]),
    )
    assert response.status_code == 201, response.text
    workspace = response.json()
    assert workspace["name"] == "Мой проект"
    assert workspace["slug"] == "moy-proekt"
    assert workspace["role"] == "owner"
    assert workspace["llm_api_key_masked"] is None
    assert UUID(workspace["id"])

    listing = await client.get("/api/v1/workspaces", headers=auth_headers(superadmin["token"]))
    assert listing.status_code == 200
    assert listing.json() == [
        {
            "id": workspace["id"],
            "name": "Мой проект",
            "slug": "moy-proekt",
            "role": "owner",
            "created_at": workspace["created_at"],
        }
    ]


async def test_slug_collision_gets_suffix(client: AsyncClient, superadmin: dict) -> None:
    first = await create_workspace(client, superadmin["token"], "Мой проект")
    second = await create_workspace(client, superadmin["token"], "Мой проект")
    assert first["slug"] == "moy-proekt"
    assert second["slug"] == "moy-proekt-2"


async def test_llm_api_key_is_encrypted_and_masked(
    client: AsyncClient,
    superadmin: dict,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    workspace = await create_workspace(client, superadmin["token"], "С ключом")
    url = f"/api/v1/workspaces/{workspace['id']}"

    patched = await client.patch(
        url,
        json={"llm_api_key": "sk-abcdefgh12345678"},
        headers=auth_headers(superadmin["token"]),
    )
    assert patched.status_code == 200, patched.text
    assert patched.json()["llm_api_key_masked"] == "sk-…5678"
    assert "llm_api_key" not in patched.json()

    async with session_factory() as session:
        stored = await session.get(Workspace, UUID(workspace["id"]))
    assert stored is not None
    assert stored.llm_api_key_encrypted
    assert "sk-abcdefgh12345678" not in stored.llm_api_key_encrypted

    renamed = await client.patch(
        url, json={"name": "Переименован"}, headers=auth_headers(superadmin["token"])
    )
    assert renamed.status_code == 200
    assert renamed.json()["name"] == "Переименован"
    assert renamed.json()["llm_api_key_masked"] == "sk-…5678"

    cleared = await client.patch(
        url, json={"llm_api_key": ""}, headers=auth_headers(superadmin["token"])
    )
    assert cleared.status_code == 200
    assert cleared.json()["llm_api_key_masked"] is None

    detail = await client.get(url, headers=auth_headers(superadmin["token"]))
    assert detail.status_code == 200
    assert detail.json()["llm_api_key_masked"] is None
    assert set(detail.json()) == {
        "id",
        "name",
        "slug",
        "role",
        "llm_api_key_masked",
        "created_at",
        "updated_at",
    }


async def test_editor_reads_admin_edits(client: AsyncClient, superadmin: dict) -> None:
    editor = await register_and_login(client, email="editor@example.com")
    workspace = await create_workspace(client, superadmin["token"], "Команда")
    await add_member(
        client,
        owner_token=superadmin["token"],
        workspace_id=workspace["id"],
        user=editor,
        role="editor",
    )
    url = f"/api/v1/workspaces/{workspace['id']}"

    read = await client.get(url, headers=auth_headers(editor["token"]))
    assert read.status_code == 200
    assert read.json()["role"] == "editor"

    denied = await client.patch(url, json={"name": "Взлом"}, headers=auth_headers(editor["token"]))
    assert denied.status_code == 403
    assert denied.json()["error"]["code"] == "forbidden"

    admin = await register_and_login(client, email="admin@example.com")
    await add_member(
        client,
        owner_token=superadmin["token"],
        workspace_id=workspace["id"],
        user=admin,
        role="admin",
    )
    allowed = await client.patch(
        url, json={"name": "Новое имя"}, headers=auth_headers(admin["token"])
    )
    assert allowed.status_code == 200
    assert allowed.json()["name"] == "Новое имя"
    assert allowed.json()["role"] == "admin"


async def test_delete_requires_owner_and_confirm(client: AsyncClient, superadmin: dict) -> None:
    admin = await register_and_login(client, email="admin2@example.com")
    workspace = await create_workspace(client, superadmin["token"], "Удаляемый")
    await add_member(
        client,
        owner_token=superadmin["token"],
        workspace_id=workspace["id"],
        user=admin,
        role="admin",
    )
    url = f"/api/v1/workspaces/{workspace['id']}"

    denied = await client.delete(url, headers=auth_headers(admin["token"]))
    assert denied.status_code == 403

    no_confirm = await client.delete(url, headers=auth_headers(superadmin["token"]))
    assert no_confirm.status_code == 400
    assert no_confirm.json()["error"]["code"] == "bad_request"

    deleted = await client.delete(
        url, params={"confirm": "true"}, headers=auth_headers(superadmin["token"])
    )
    assert deleted.status_code == 204

    missing = await client.get(url, headers=auth_headers(superadmin["token"]))
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "not_found"


async def test_superadmin_sees_all_regular_only_own(client: AsyncClient, superadmin: dict) -> None:
    owner = await register_and_login(client, email="owner@example.com")
    workspace = await create_workspace(client, owner["token"], "Клиент")

    own_list = await client.get("/api/v1/workspaces", headers=auth_headers(owner["token"]))
    assert own_list.status_code == 200
    assert [(item["id"], item["role"]) for item in own_list.json()] == [(workspace["id"], "owner")]

    all_list = await client.get("/api/v1/workspaces", headers=auth_headers(superadmin["token"]))
    assert all_list.status_code == 200
    assert [(item["id"], item["role"]) for item in all_list.json()] == [(workspace["id"], "owner")]

    me = await client.get("/api/v1/auth/me", headers=auth_headers(superadmin["token"]))
    assert me.json()["memberships"] == [
        {"workspace_id": workspace["id"], "workspace_name": "Клиент", "role": "owner"}
    ]


async def test_non_member_is_forbidden_and_unknown_workspace_is_404(
    client: AsyncClient, superadmin: dict
) -> None:
    outsider = await register_and_login(client, email="outsider@example.com")
    workspace = await create_workspace(client, superadmin["token"], "Закрытый")

    forbidden = await client.get(
        f"/api/v1/workspaces/{workspace['id']}", headers=auth_headers(outsider["token"])
    )
    assert forbidden.status_code == 403

    missing = await client.get(
        f"/api/v1/workspaces/{uuid4()}", headers=auth_headers(outsider["token"])
    )
    assert missing.status_code == 404


async def test_members_list_shows_roles(client: AsyncClient, superadmin: dict) -> None:
    editor = await register_and_login(client, email="team-editor@example.com")
    workspace = await create_workspace(client, superadmin["token"], "С участниками")
    await add_member(
        client,
        owner_token=superadmin["token"],
        workspace_id=workspace["id"],
        user=editor,
        role="editor",
    )

    response = await client.get(
        f"/api/v1/workspaces/{workspace['id']}/members",
        headers=auth_headers(editor["token"]),
    )
    assert response.status_code == 200, response.text
    members = {member["email"]: member["role"] for member in response.json()}
    assert members == {
        "super@example.com": "owner",
        "team-editor@example.com": "editor",
    }


async def test_invite_created_and_accepted_once(client: AsyncClient, superadmin: dict) -> None:
    invitee = await register_and_login(client, email="invitee@example.com")
    workspace = await create_workspace(client, superadmin["token"], "Приглашения")

    invite = await invite_member(
        client,
        owner_token=superadmin["token"],
        workspace_id=workspace["id"],
        email="invitee@example.com",
        role="editor",
    )
    assert set(invite) == {"id", "email", "role", "expires_at", "token"}
    assert invite["email"] == "invitee@example.com"
    assert invite["role"] == "editor"

    pending = await client.get(
        f"/api/v1/workspaces/{workspace['id']}/invites",
        headers=auth_headers(superadmin["token"]),
    )
    assert pending.status_code == 200
    assert [item["id"] for item in pending.json()] == [invite["id"]]

    accepted = await accept_invite(client, token=invitee["token"], invite_token=invite["token"])
    assert accepted.status_code == 200, accepted.text
    assert accepted.json() == {"workspace_id": workspace["id"], "role": "editor"}

    repeated = await accept_invite(client, token=invitee["token"], invite_token=invite["token"])
    assert repeated.status_code == 409
    assert repeated.json()["error"]["code"] == "conflict"

    detail = await client.get(
        f"/api/v1/workspaces/{workspace['id']}", headers=auth_headers(invitee["token"])
    )
    assert detail.json()["role"] == "editor"


async def test_expired_invite_rejected(
    client: AsyncClient,
    superadmin: dict,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    invitee = await register_and_login(client, email="late@example.com")
    workspace = await create_workspace(client, superadmin["token"], "Просрочка")
    invite = await invite_member(
        client,
        owner_token=superadmin["token"],
        workspace_id=workspace["id"],
        email="late@example.com",
        role="editor",
    )

    async with session_factory() as session:
        stored = await session.get(Invite, UUID(invite["id"]))
        assert stored is not None
        stored.expires_at = utcnow() - timedelta(minutes=1)
        await session.commit()

    response = await accept_invite(client, token=invitee["token"], invite_token=invite["token"])
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "bad_request"


async def test_accept_invite_rejects_unconfirmed_user(
    client: AsyncClient,
    superadmin: dict,
    session_factory: async_sessionmaker[AsyncSession],
    email_outbox,
) -> None:
    registered = await register_user(client, email="invited-unconfirmed@example.com")
    confirm_token = extract_token_from_link(email_outbox.last_body(), "/confirm-email")
    workspace = await create_workspace(client, superadmin["token"], "Подтверждение email")
    invite = await invite_member(
        client,
        owner_token=superadmin["token"],
        workspace_id=workspace["id"],
        email="invited-unconfirmed@example.com",
        role="editor",
    )

    access_token, _ = create_access_token(UUID(registered["id"]))
    denied = await accept_invite(client, token=access_token, invite_token=invite["token"])
    assert denied.status_code == 403, denied.text
    assert denied.json()["error"]["code"] == "email_not_confirmed"

    async with session_factory() as session:
        user = await users_repository.get_by_email(session, "invited-unconfirmed@example.com")
        assert user is not None
        with pytest.raises(EmailNotConfirmedError):
            await AcceptInviteAction(session).handle(user=user, token=invite["token"])

    confirmed = await client.post("/api/v1/auth/confirm-email", json={"token": confirm_token})
    assert confirmed.status_code == 200, confirmed.text
    login = await client.post(
        "/api/v1/auth/login",
        json={
            "email": "invited-unconfirmed@example.com",
            "password": DEFAULT_PASSWORD,
            "remember_me": False,
        },
    )
    assert login.status_code == 200, login.text

    accepted = await accept_invite(
        client, token=login.json()["access_token"], invite_token=invite["token"]
    )
    assert accepted.status_code == 200, accepted.text
    assert accepted.json() == {"workspace_id": workspace["id"], "role": "editor"}


async def test_invite_email_mismatch_rejected(client: AsyncClient, superadmin: dict) -> None:
    other = await register_and_login(client, email="other@example.com")
    workspace = await create_workspace(client, superadmin["token"], "Чужое приглашение")
    invite = await invite_member(
        client,
        owner_token=superadmin["token"],
        workspace_id=workspace["id"],
        email="wanted@example.com",
        role="editor",
    )
    response = await accept_invite(client, token=other["token"], invite_token=invite["token"])
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "forbidden"


async def test_invite_owner_role_is_validation_error(client: AsyncClient, superadmin: dict) -> None:
    workspace = await create_workspace(client, superadmin["token"], "Владельцы")
    response = await client.post(
        f"/api/v1/workspaces/{workspace['id']}/invites",
        json={"email": "new@example.com", "role": "owner"},
        headers=auth_headers(superadmin["token"]),
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_failed"


async def test_invites_require_admin(client: AsyncClient, superadmin: dict) -> None:
    editor = await register_and_login(client, email="invite-editor@example.com")
    workspace = await create_workspace(client, superadmin["token"], "Права")
    await add_member(
        client,
        owner_token=superadmin["token"],
        workspace_id=workspace["id"],
        user=editor,
        role="editor",
    )
    create_denied = await client.post(
        f"/api/v1/workspaces/{workspace['id']}/invites",
        json={"email": "someone@example.com", "role": "editor"},
        headers=auth_headers(editor["token"]),
    )
    assert create_denied.status_code == 403

    list_denied = await client.get(
        f"/api/v1/workspaces/{workspace['id']}/invites",
        headers=auth_headers(editor["token"]),
    )
    assert list_denied.status_code == 403


async def test_admin_can_revoke_invite(client: AsyncClient, superadmin: dict) -> None:
    admin = await register_and_login(client, email="revoker@example.com")
    workspace = await create_workspace(client, superadmin["token"], "Отзыв")
    await add_member(
        client,
        owner_token=superadmin["token"],
        workspace_id=workspace["id"],
        user=admin,
        role="admin",
    )
    invite = await invite_member(
        client,
        owner_token=superadmin["token"],
        workspace_id=workspace["id"],
        email="pending@example.com",
        role="editor",
    )
    deleted = await client.delete(
        f"/api/v1/workspaces/{workspace['id']}/invites/{invite['id']}",
        headers=auth_headers(admin["token"]),
    )
    assert deleted.status_code == 204

    pending = await client.get(
        f"/api/v1/workspaces/{workspace['id']}/invites",
        headers=auth_headers(admin["token"]),
    )
    assert pending.json() == []


async def test_duplicate_pending_invite_is_conflict(client: AsyncClient, superadmin: dict) -> None:
    workspace = await create_workspace(client, superadmin["token"], "Дубли")
    first = await invite_member(
        client,
        owner_token=superadmin["token"],
        workspace_id=workspace["id"],
        email="duplicate@example.com",
        role="editor",
    )
    assert first["email"] == "duplicate@example.com"
    second = await client.post(
        f"/api/v1/workspaces/{workspace['id']}/invites",
        json={"email": "duplicate@example.com", "role": "admin"},
        headers=auth_headers(superadmin["token"]),
    )
    assert second.status_code == 409
    assert second.json()["error"]["code"] == "conflict"


async def test_workspace_rows_are_persisted(
    client: AsyncClient,
    superadmin: dict,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    workspace = await create_workspace(client, superadmin["token"], "Персист")
    async with session_factory() as session:
        stored = await session.scalar(
            select(Workspace).where(Workspace.id == UUID(workspace["id"]))
        )
    assert stored is not None
    assert stored.slug == "persist"
