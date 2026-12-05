"""Матрица ролей и формат ошибок."""

from uuid import uuid4

from httpx import AsyncClient

from tests.conftest import (
    add_member,
    auth_headers,
    create_workspace,
    invite_member,
    register_and_login,
)


async def test_workspaces_require_bearer(client: AsyncClient) -> None:
    response = await client.get("/api/v1/workspaces")
    assert response.status_code == 401
    body = response.json()
    assert body["error"]["code"] == "unauthenticated"
    assert set(body["error"]) == {"code", "message", "details"}


async def test_validation_error_format(client: AsyncClient) -> None:
    response = await client.post(
        "/api/v1/auth/register",
        json={"email": "not-an-email", "password": "short", "full_name": ""},
    )
    assert response.status_code == 422
    body = response.json()["error"]
    assert body["code"] == "validation_failed"
    assert body["message"]
    assert isinstance(body["details"], list)
    assert {"loc", "msg", "type"} <= set(body["details"][0])


async def test_unknown_route_uses_error_envelope(client: AsyncClient) -> None:
    response = await client.get("/api/v1/does-not-exist")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"


async def test_health(client: AsyncClient) -> None:
    response = await client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "db": "ok"}


async def test_editor_can_read_but_not_write(client: AsyncClient, superadmin: dict) -> None:
    editor = await register_and_login(client, email="rbac-editor@example.com")
    workspace = await create_workspace(client, superadmin["token"], "RBAC editor")
    await add_member(
        client,
        owner_token=superadmin["token"],
        workspace_id=workspace["id"],
        user=editor,
        role="editor",
    )
    base = f"/api/v1/workspaces/{workspace['id']}"

    assert (await client.get(base, headers=auth_headers(editor["token"]))).status_code == 200
    assert (
        await client.get(f"{base}/members", headers=auth_headers(editor["token"]))
    ).status_code == 200

    assert (
        await client.patch(base, json={"name": "Нельзя"}, headers=auth_headers(editor["token"]))
    ).status_code == 403
    assert (
        await client.post(
            f"{base}/invites",
            json={"email": "x@example.com", "role": "editor"},
            headers=auth_headers(editor["token"]),
        )
    ).status_code == 403
    assert (
        await client.delete(base, params={"confirm": "true"}, headers=auth_headers(editor["token"]))
    ).status_code == 403


async def test_admin_can_manage_but_not_delete(client: AsyncClient, superadmin: dict) -> None:
    admin = await register_and_login(client, email="rbac-admin@example.com")
    workspace = await create_workspace(client, superadmin["token"], "RBAC admin")
    await add_member(
        client,
        owner_token=superadmin["token"],
        workspace_id=workspace["id"],
        user=admin,
        role="admin",
    )
    base = f"/api/v1/workspaces/{workspace['id']}"

    patched = await client.patch(
        base, json={"name": "Admin edit"}, headers=auth_headers(admin["token"])
    )
    assert patched.status_code == 200

    invite = await client.post(
        f"{base}/invites",
        json={"email": "invited-by-admin@example.com", "role": "editor"},
        headers=auth_headers(admin["token"]),
    )
    assert invite.status_code == 201
    invites = await client.get(f"{base}/invites", headers=auth_headers(admin["token"]))
    assert invites.status_code == 200

    denied = await client.delete(
        base, params={"confirm": "true"}, headers=auth_headers(admin["token"])
    )
    assert denied.status_code == 403
    assert denied.json()["error"]["code"] == "forbidden"


async def test_owner_can_delete_with_confirm(client: AsyncClient, superadmin: dict) -> None:
    owner = await register_and_login(client, email="rbac-owner@example.com")
    workspace = await create_workspace(client, owner["token"], "RBAC owner")
    base = f"/api/v1/workspaces/{workspace['id']}"

    assert (await client.get(base, headers=auth_headers(owner["token"]))).status_code == 200
    assert (await client.delete(base, headers=auth_headers(owner["token"]))).status_code == 400
    deleted = await client.delete(
        base, params={"confirm": "true"}, headers=auth_headers(owner["token"])
    )
    assert deleted.status_code == 204


async def test_superadmin_has_owner_access_everywhere(
    client: AsyncClient, superadmin: dict
) -> None:
    owner = await register_and_login(client, email="foreign-owner@example.com")
    workspace = await create_workspace(client, owner["token"], "Чужой workspace")
    base = f"/api/v1/workspaces/{workspace['id']}"

    patched = await client.patch(
        base, json={"name": "Правка супер-админом"}, headers=auth_headers(superadmin["token"])
    )
    assert patched.status_code == 200
    assert patched.json()["role"] == "owner"

    deleted = await client.delete(
        base, params={"confirm": "true"}, headers=auth_headers(superadmin["token"])
    )
    assert deleted.status_code == 204


async def test_accept_invite_requires_auth(client: AsyncClient, superadmin: dict) -> None:
    workspace = await create_workspace(client, superadmin["token"], "Приглашение")
    invite = await invite_member(
        client,
        owner_token=superadmin["token"],
        workspace_id=workspace["id"],
        email="no-auth@example.com",
        role="editor",
    )
    response = await client.post(f"/api/v1/invites/{invite['token']}/accept")
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "unauthenticated"


async def test_unknown_invite_is_not_found(client: AsyncClient, superadmin: dict) -> None:
    response = await client.post(
        f"/api/v1/invites/{uuid4()}/accept", headers=auth_headers(superadmin["token"])
    )
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"


async def test_invite_unknown_workspace_returns_404(client: AsyncClient, superadmin: dict) -> None:
    response = await client.post(
        f"/api/v1/workspaces/{uuid4()}/invites",
        json={"email": "x@example.com", "role": "editor"},
        headers=auth_headers(superadmin["token"]),
    )
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"
