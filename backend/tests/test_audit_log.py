"""Журнал действий: точки записи, доступ по ролям, фильтры и пагинация."""

from uuid import UUID, uuid4

from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.modules.audit.models import AuditLog
from app.modules.audit.service import record_audit
from tests.conftest import (
    accept_invite,
    add_member,
    auth_headers,
    create_api_key,
    create_assistant,
    create_workspace,
    invite_member,
    register_and_login,
)


async def audit_rows(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    workspace_id: str | UUID | None = None,
    action: str | None = None,
) -> list[AuditLog]:
    async with session_factory() as session:
        stmt = select(AuditLog).order_by(AuditLog.created_at, AuditLog.id)
        if workspace_id is not None:
            stmt = stmt.where(AuditLog.workspace_id == UUID(str(workspace_id)))
        if action is not None:
            stmt = stmt.where(AuditLog.action == action)
        return list((await session.scalars(stmt)).all())


async def test_invite_lifecycle_is_audited(
    client: AsyncClient, superadmin: dict, session_factory: async_sessionmaker[AsyncSession]
) -> None:
    invitee = await register_and_login(client, email="audit-invitee@example.com")
    workspace = await create_workspace(client, superadmin["token"], "Журнал приглашений")

    invite = await invite_member(
        client,
        owner_token=superadmin["token"],
        workspace_id=workspace["id"],
        email=invitee["email"],
        role="editor",
    )
    [created] = await audit_rows(session_factory, action="workspace.invite_created")
    assert created.workspace_id == UUID(workspace["id"])
    assert created.actor_user_id == UUID(superadmin["id"])
    assert created.actor_email == superadmin["email"]
    assert created.target_type == "invite"
    assert created.target_id == invite["id"]
    assert created.details == {"email": invitee["email"], "role": "editor"}

    duplicate = await client.post(
        f"/api/v1/workspaces/{workspace['id']}/invites",
        json={"email": invitee["email"], "role": "editor"},
        headers=auth_headers(superadmin["token"]),
    )
    assert duplicate.status_code == 409
    assert len(await audit_rows(session_factory, action="workspace.invite_created")) == 1

    accepted = await accept_invite(client, token=invitee["token"], invite_token=invite["token"])
    assert accepted.status_code == 200, accepted.text
    [accepted_row] = await audit_rows(session_factory, action="workspace.invite_accepted")
    assert accepted_row.workspace_id == UUID(workspace["id"])
    assert accepted_row.actor_user_id == UUID(invitee["id"])
    assert accepted_row.actor_email == invitee["email"]
    assert accepted_row.target_type == "invite"
    assert accepted_row.target_id == invite["id"]
    assert accepted_row.details == {"email": invitee["email"], "role": "editor"}

    repeated = await accept_invite(client, token=invitee["token"], invite_token=invite["token"])
    assert repeated.status_code == 409
    assert len(await audit_rows(session_factory, action="workspace.invite_accepted")) == 1

    second = await invite_member(
        client,
        owner_token=superadmin["token"],
        workspace_id=workspace["id"],
        email="pending-audit@example.com",
        role="admin",
    )
    revoked = await client.delete(
        f"/api/v1/workspaces/{workspace['id']}/invites/{second['id']}",
        headers=auth_headers(superadmin["token"]),
    )
    assert revoked.status_code == 204
    [revoked_row] = await audit_rows(session_factory, action="workspace.invite_revoked")
    assert revoked_row.workspace_id == UUID(workspace["id"])
    assert revoked_row.actor_user_id == UUID(superadmin["id"])
    assert revoked_row.actor_email == superadmin["email"]
    assert revoked_row.target_type == "invite"
    assert revoked_row.target_id == second["id"]

    missing = await client.delete(
        f"/api/v1/workspaces/{workspace['id']}/invites/{uuid4()}",
        headers=auth_headers(superadmin["token"]),
    )
    assert missing.status_code == 404
    assert len(await audit_rows(session_factory, action="workspace.invite_revoked")) == 1


async def test_api_key_lifecycle_is_audited(
    client: AsyncClient, superadmin: dict, session_factory: async_sessionmaker[AsyncSession]
) -> None:
    workspace = await create_workspace(client, superadmin["token"], "Журнал ключей")
    assistant = await create_assistant(client, superadmin["token"], workspace["id"])
    created = await create_api_key(client, superadmin["token"], workspace["id"], assistant["id"])
    base = f"/api/v1/workspaces/{workspace['id']}/assistants/{assistant['id']}/api-keys"

    [created_row] = await audit_rows(session_factory, action="api_key.created")
    assert created_row.workspace_id == UUID(workspace["id"])
    assert created_row.actor_user_id == UUID(superadmin["id"])
    assert created_row.actor_email == superadmin["email"]
    assert created_row.target_type == "api_key"
    assert created_row.target_id == created["id"]
    assert created_row.details == {
        "assistant_id": assistant["id"],
        "key_id": created["id"],
        "prefix": created["prefix"],
        "last4": created["last4"],
    }
    assert created["key"] not in str(created_row.details)

    conflict = await client.post(base, headers=auth_headers(superadmin["token"]))
    assert conflict.status_code == 409
    assert len(await audit_rows(session_factory, action="api_key.created")) == 1

    rotated = await client.post(f"{base}/rotate", headers=auth_headers(superadmin["token"]))
    assert rotated.status_code == 201, rotated.text
    rotated_key = rotated.json()
    [rotated_row] = await audit_rows(session_factory, action="api_key.rotated")
    assert rotated_row.workspace_id == UUID(workspace["id"])
    assert rotated_row.actor_email == superadmin["email"]
    assert rotated_row.target_id == rotated_key["id"]
    assert rotated_row.details == {
        "assistant_id": assistant["id"],
        "key_id": rotated_key["id"],
        "prefix": rotated_key["prefix"],
        "last4": rotated_key["last4"],
    }
    assert rotated_key["key"] not in str(rotated_row.details)

    revoked = await client.post(
        f"{base}/{rotated_key['id']}/revoke", headers=auth_headers(superadmin["token"])
    )
    assert revoked.status_code == 200, revoked.text
    [revoked_row] = await audit_rows(session_factory, action="api_key.revoked")
    assert revoked_row.workspace_id == UUID(workspace["id"])
    assert revoked_row.actor_email == superadmin["email"]
    assert revoked_row.target_type == "api_key"
    assert revoked_row.target_id == rotated_key["id"]
    assert revoked_row.details == {
        "assistant_id": assistant["id"],
        "key_id": rotated_key["id"],
        "prefix": rotated_key["prefix"],
        "last4": rotated_key["last4"],
    }

    unknown = await client.post(
        f"{base}/{uuid4()}/revoke", headers=auth_headers(superadmin["token"])
    )
    assert unknown.status_code == 404
    assert len(await audit_rows(session_factory, action="api_key.revoked")) == 1


async def test_billing_admin_actions_are_audited(
    client: AsyncClient, superadmin: dict, session_factory: async_sessionmaker[AsyncSession]
) -> None:
    workspace = await create_workspace(client, superadmin["token"], "Журнал биллинга")
    saved = await client.put(
        "/api/v1/admin/billing/settings",
        json={"request_price_minor": 250},
        headers=auth_headers(superadmin["token"]),
    )
    assert saved.status_code == 200, saved.text
    [price_row] = await audit_rows(session_factory, action="billing.request_price_updated")
    assert price_row.workspace_id is None
    assert price_row.actor_user_id == UUID(superadmin["id"])
    assert price_row.actor_email == superadmin["email"]
    assert price_row.target_type == "billing_settings"
    assert price_row.details == {"request_price_minor": 250}

    topup_url = f"/api/v1/admin/accounts/{workspace['id']}/balance"
    headers = {**auth_headers(superadmin["token"]), "Idempotency-Key": "audit-topup-1"}
    first = await client.post(topup_url, json={"amount_minor": 500}, headers=headers)
    assert first.status_code == 200, first.text
    [topup_row] = await audit_rows(session_factory, action="billing.balance_topped_up")
    assert topup_row.workspace_id == UUID(workspace["id"])
    assert topup_row.actor_user_id == UUID(superadmin["id"])
    assert topup_row.actor_email == superadmin["email"]
    assert topup_row.target_type == "workspace"
    assert topup_row.target_id == workspace["id"]
    assert topup_row.details == {
        "amount_minor": 500,
        "credited_minor": 500,
        "bonus_minor": 0,
        "promo_code": None,
    }
    replay = await client.post(topup_url, json={"amount_minor": 500}, headers=headers)
    assert replay.status_code == 200, replay.text
    assert len(await audit_rows(session_factory, action="billing.balance_topped_up")) == 1

    created = await client.post(
        "/api/v1/admin/promo-codes",
        json={"code": "audit10", "kind": "discount", "percent": 10},
        headers=auth_headers(superadmin["token"]),
    )
    assert created.status_code == 201, created.text
    promo = created.json()
    [created_row] = await audit_rows(session_factory, action="billing.promo_created")
    assert created_row.workspace_id is None
    assert created_row.actor_email == superadmin["email"]
    assert created_row.target_type == "promo_code"
    assert created_row.target_id == promo["id"]
    assert created_row.details == {
        "code": "AUDIT10",
        "kind": "discount",
        "percent": 10,
        "is_active": True,
    }

    duplicate = await client.post(
        "/api/v1/admin/promo-codes",
        json={"code": "AUDIT10", "kind": "bonus", "percent": 5},
        headers=auth_headers(superadmin["token"]),
    )
    assert duplicate.status_code == 409
    assert len(await audit_rows(session_factory, action="billing.promo_created")) == 1

    updated = await client.patch(
        f"/api/v1/admin/promo-codes/{promo['id']}",
        json={"percent": 20, "is_active": False},
        headers=auth_headers(superadmin["token"]),
    )
    assert updated.status_code == 200, updated.text
    [updated_row] = await audit_rows(session_factory, action="billing.promo_updated")
    assert updated_row.target_id == promo["id"]
    assert updated_row.details == {"code": "AUDIT10", "fields": ["is_active", "percent"]}

    deleted = await client.delete(
        f"/api/v1/admin/promo-codes/{promo['id']}",
        headers=auth_headers(superadmin["token"]),
    )
    assert deleted.status_code == 204
    [deleted_row] = await audit_rows(session_factory, action="billing.promo_deleted")
    assert deleted_row.target_id == promo["id"]
    assert deleted_row.details == {"code": "AUDIT10"}

    missing = await client.delete(
        f"/api/v1/admin/promo-codes/{uuid4()}",
        headers=auth_headers(superadmin["token"]),
    )
    assert missing.status_code == 404
    assert len(await audit_rows(session_factory, action="billing.promo_deleted")) == 1


async def test_audit_logs_access_by_roles(client: AsyncClient, superadmin: dict) -> None:
    owner = await register_and_login(client, email="audit-owner@example.com")
    admin = await register_and_login(client, email="audit-admin@example.com")
    editor = await register_and_login(client, email="audit-editor@example.com")
    outsider = await register_and_login(client, email="audit-outsider@example.com")
    workspace = await create_workspace(client, owner["token"], "Журнал ролей")
    await add_member(
        client,
        owner_token=owner["token"],
        workspace_id=workspace["id"],
        user=admin,
        role="admin",
    )
    await add_member(
        client,
        owner_token=owner["token"],
        workspace_id=workspace["id"],
        user=editor,
        role="editor",
    )
    url = f"/api/v1/workspaces/{workspace['id']}/audit-logs"

    owner_logs = await client.get(url, headers=auth_headers(owner["token"]))
    assert owner_logs.status_code == 200, owner_logs.text
    assert {row["action"] for row in owner_logs.json()} == {
        "workspace.invite_created",
        "workspace.invite_accepted",
    }
    admin_logs = await client.get(url, headers=auth_headers(admin["token"]))
    assert admin_logs.status_code == 200
    assert {row["action"] for row in admin_logs.json()} == {
        "workspace.invite_created",
        "workspace.invite_accepted",
    }

    editor_denied = await client.get(url, headers=auth_headers(editor["token"]))
    assert editor_denied.status_code == 403
    assert editor_denied.json()["error"]["code"] == "forbidden"

    outsider_denied = await client.get(url, headers=auth_headers(outsider["token"]))
    assert outsider_denied.status_code == 403

    missing = await client.get(
        f"/api/v1/workspaces/{uuid4()}/audit-logs", headers=auth_headers(owner["token"])
    )
    assert missing.status_code == 404

    anonymous = await client.get(url)
    assert anonymous.status_code == 401


async def test_superadmin_reads_global_log_with_filters_and_pages(
    client: AsyncClient, superadmin: dict
) -> None:
    owner = await register_and_login(client, email="audit-global-owner@example.com")
    first = await create_workspace(client, owner["token"], "Первый журнал")
    second = await create_workspace(client, owner["token"], "Второй журнал")
    invites = [
        await invite_member(
            client,
            owner_token=owner["token"],
            workspace_id=first["id"],
            email=email,
            role="editor",
        )
        for email in ("one@example.com", "two@example.com", "three@example.com")
    ]
    await invite_member(
        client,
        owner_token=owner["token"],
        workspace_id=second["id"],
        email="four@example.com",
        role="admin",
    )
    promo = await client.post(
        "/api/v1/admin/promo-codes",
        json={"code": "global1", "kind": "discount", "percent": 5},
        headers=auth_headers(superadmin["token"]),
    )
    assert promo.status_code == 201, promo.text

    denied = await client.get("/api/v1/admin/audit-logs", headers=auth_headers(owner["token"]))
    assert denied.status_code == 403

    global_log = await client.get(
        "/api/v1/admin/audit-logs", headers=auth_headers(superadmin["token"])
    )
    assert global_log.status_code == 200, global_log.text
    actions = {row["action"] for row in global_log.json()}
    assert {"workspace.invite_created", "billing.promo_created"} <= actions
    promo_rows = [row for row in global_log.json() if row["action"] == "billing.promo_created"]
    assert promo_rows[0]["workspace_id"] is None
    assert promo_rows[0]["target_id"] == promo.json()["id"]

    filtered = await client.get(
        "/api/v1/admin/audit-logs",
        params={"workspace_id": second["id"], "action": "workspace.invite_created"},
        headers=auth_headers(superadmin["token"]),
    )
    assert filtered.status_code == 200, filtered.text
    assert len(filtered.json()) == 1
    assert filtered.json()[0]["workspace_id"] == second["id"]

    by_action = await client.get(
        "/api/v1/admin/audit-logs",
        params={"action": "billing.promo_created"},
        headers=auth_headers(superadmin["token"]),
    )
    assert [row["target_id"] for row in by_action.json()] == [promo.json()["id"]]

    invited_ids = [invite["id"] for invite in invites]
    page_one = await client.get(
        "/api/v1/admin/audit-logs",
        params={
            "workspace_id": first["id"],
            "action": "workspace.invite_created",
            "page": 1,
            "page_size": 2,
        },
        headers=auth_headers(superadmin["token"]),
    )
    assert page_one.status_code == 200, page_one.text
    assert [row["target_id"] for row in page_one.json()] == invited_ids[::-1][:2]
    page_two = await client.get(
        "/api/v1/admin/audit-logs",
        params={
            "workspace_id": first["id"],
            "action": "workspace.invite_created",
            "page": 2,
            "page_size": 2,
        },
        headers=auth_headers(superadmin["token"]),
    )
    assert page_two.status_code == 200, page_two.text
    assert [row["target_id"] for row in page_two.json()] == invited_ids[:1]

    filtered_workspace = await client.get(
        f"/api/v1/workspaces/{first['id']}/audit-logs",
        params={"action": "workspace.invite_created", "target_type": "invite"},
        headers=auth_headers(owner["token"]),
    )
    assert filtered_workspace.status_code == 200, filtered_workspace.text
    assert len(filtered_workspace.json()) == 3
    other_type = await client.get(
        f"/api/v1/workspaces/{first['id']}/audit-logs",
        params={"target_type": "api_key"},
        headers=auth_headers(owner["token"]),
    )
    assert other_type.status_code == 200
    assert other_type.json() == []


async def test_record_audit_waits_for_caller_commit(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async with session_factory() as session:
        record_audit(
            session,
            actor=None,
            workspace_id=None,
            action="test.rolled_back",
            target_type="test",
            details={"reason": "rollback"},
        )
        await session.rollback()

    async with session_factory() as session:
        stored = await session.scalar(select(AuditLog).where(AuditLog.action == "test.rolled_back"))
    assert stored is None

    async with session_factory() as session:
        record_audit(
            session,
            actor=None,
            workspace_id=None,
            action="test.committed",
            target_type="test",
        )
        await session.commit()

    async with session_factory() as session:
        stored = await session.scalar(select(AuditLog).where(AuditLog.action == "test.committed"))
    assert stored is not None
    assert stored.actor_user_id is None
    assert stored.actor_email is None
    assert stored.workspace_id is None
    assert stored.details is None
