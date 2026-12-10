"""API панели: список заявок, карточка, повторная отправка и статус с правами ролей."""

from uuid import UUID, uuid4

from httpx import AsyncClient

from app.modules.leads.models import Lead
from app.shared.enums import Channel, LeadDeliveryStatus, LeadSource
from app.shared.time import utcnow
from tests.conftest import (
    VALID_BOT_TOKEN,
    add_member,
    auth_headers,
    create_assistant,
    create_workspace,
    register_and_login,
)

ADMIN_ID = 333


async def make_lead(
    session_factory,
    *,
    assistant_id: str,
    workspace_id: str,
    contact: str = "+7 999 000-00-00",
    delivery_status: LeadDeliveryStatus = LeadDeliveryStatus.DELIVERED,
) -> UUID:
    async with session_factory() as session:
        lead = Lead(
            workspace_id=UUID(workspace_id),
            assistant_id=UUID(assistant_id),
            channel=Channel.TELEGRAM,
            external_user_id="42",
            source=LeadSource.CHAT,
            client_name="Иван",
            contact=contact,
            service="Стрижка",
            preferred_time="завтра",
            comment="Первый раз",
            details={"price": "1500"},
            delivery_status=delivery_status,
            delivered_count=1 if delivery_status is LeadDeliveryStatus.DELIVERED else 0,
            delivered_at=(utcnow() if delivery_status is LeadDeliveryStatus.DELIVERED else None),
        )
        session.add(lead)
        await session.commit()
        return lead.id


async def setup(
    client: AsyncClient, superadmin: dict, session_factory, *, name: str = "Заявки"
) -> tuple[dict, dict, UUID]:
    workspace = await create_workspace(client, superadmin["token"], name)
    assistant = await create_assistant(
        client,
        superadmin["token"],
        workspace["id"],
        bot_token=VALID_BOT_TOKEN,
        admin_ids=[ADMIN_ID],
    )
    lead_id = await make_lead(
        session_factory, assistant_id=assistant["id"], workspace_id=workspace["id"]
    )
    return workspace, assistant, lead_id


def leads_url(workspace: dict, assistant: dict, suffix: str = "") -> str:
    return f"/api/v1/workspaces/{workspace['id']}/assistants/{assistant['id']}/leads{suffix}"


async def test_list_returns_lead_fields(
    client: AsyncClient, superadmin: dict, session_factory
) -> None:
    workspace, assistant, lead_id = await setup(client, superadmin, session_factory)

    response = await client.get(
        leads_url(workspace, assistant), headers=auth_headers(superadmin["token"])
    )

    assert response.status_code == 200, response.text
    [item] = response.json()
    assert item["id"] == str(lead_id)
    assert item["assistant_id"] == assistant["id"]
    assert item["workspace_id"] == workspace["id"]
    assert item["status"] == "new"
    assert item["delivery_status"] == "delivered"
    assert item["delivered_count"] == 1
    assert item["delivery_errors"] == []
    assert item["channel"] == "telegram"
    assert item["source"] == "chat"
    assert item["contact"] == "+7 999 000-00-00"
    assert item["details"] == {"price": "1500"}
    assert item["decided_by"] is None
    assert item["delivered_at"] is not None
    assert item["created_at"] and item["updated_at"]


async def test_list_filters_by_status_and_delivery(
    client: AsyncClient, superadmin: dict, session_factory
) -> None:
    workspace, assistant, _ = await setup(client, superadmin, session_factory)
    await make_lead(
        session_factory,
        assistant_id=assistant["id"],
        workspace_id=workspace["id"],
        contact="+7 999 000-11-22",
        delivery_status=LeadDeliveryStatus.NO_ADMINS,
    )

    failed = await client.get(
        leads_url(workspace, assistant) + "?delivery_status=no_admins",
        headers=auth_headers(superadmin["token"]),
    )
    done = await client.get(
        leads_url(workspace, assistant) + "?status=done",
        headers=auth_headers(superadmin["token"]),
    )
    page = await client.get(
        leads_url(workspace, assistant) + "?page=1&page_size=1",
        headers=auth_headers(superadmin["token"]),
    )

    assert failed.status_code == 200, failed.text
    assert [item["contact"] for item in failed.json()] == ["+7 999 000-11-22"]
    assert done.status_code == 200, done.text
    assert done.json() == []
    assert page.status_code == 200, page.text
    assert len(page.json()) == 1


async def test_get_one_and_not_found(
    client: AsyncClient, superadmin: dict, session_factory
) -> None:
    workspace, assistant, lead_id = await setup(client, superadmin, session_factory)

    response = await client.get(
        leads_url(workspace, assistant, f"/{lead_id}"),
        headers=auth_headers(superadmin["token"]),
    )
    missing = await client.get(
        leads_url(workspace, assistant, f"/{uuid4()}"),
        headers=auth_headers(superadmin["token"]),
    )

    assert response.status_code == 200, response.text
    assert response.json()["id"] == str(lead_id)
    assert missing.status_code == 404, missing.text
    assert missing.json()["error"]["code"] == "not_found"


async def test_lead_of_other_assistant_is_not_found(
    client: AsyncClient, superadmin: dict, session_factory
) -> None:
    workspace, assistant, _ = await setup(client, superadmin, session_factory)
    other = await create_assistant(client, superadmin["token"], workspace["id"], name="Другой")
    foreign = await make_lead(
        session_factory, assistant_id=other["id"], workspace_id=workspace["id"]
    )

    response = await client.get(
        leads_url(workspace, assistant, f"/{foreign}"),
        headers=auth_headers(superadmin["token"]),
    )

    assert response.status_code == 404, response.text
    assert response.json()["error"]["code"] == "not_found"


async def test_resend_delivers_card_again(
    client: AsyncClient, superadmin: dict, session_factory, telegram
) -> None:
    workspace, assistant, lead_id = await setup(client, superadmin, session_factory)
    async with session_factory() as session:
        lead = await session.get(Lead, lead_id)
        lead.delivery_status = LeadDeliveryStatus.NO_ADMINS
        lead.delivered_count = 0
        await session.commit()

    response = await client.post(
        leads_url(workspace, assistant, f"/{lead_id}/resend"),
        headers=auth_headers(superadmin["token"]),
    )

    assert response.status_code == 200, response.text
    assert response.json()["delivery_status"] == "delivered"
    assert response.json()["delivered_count"] == 1
    [card] = [
        payload
        for method, payload in telegram.calls
        if method == "sendMessage" and payload.get("chat_id") == ADMIN_ID
    ]
    assert "Иван" in str(card["text"])
    # Карточка информационная: кнопок решения у неё нет.
    assert "reply_markup" not in card


async def test_patch_switches_status_between_new_and_done(
    client: AsyncClient, superadmin: dict, session_factory
) -> None:
    workspace, assistant, lead_id = await setup(client, superadmin, session_factory)

    done = await client.patch(
        leads_url(workspace, assistant, f"/{lead_id}"),
        json={"status": "done"},
        headers=auth_headers(superadmin["token"]),
    )
    back = await client.patch(
        leads_url(workspace, assistant, f"/{lead_id}"),
        json={"status": "new"},
        headers=auth_headers(superadmin["token"]),
    )
    invalid = await client.patch(
        leads_url(workspace, assistant, f"/{lead_id}"),
        json={"status": "unknown"},
        headers=auth_headers(superadmin["token"]),
    )

    assert done.status_code == 200, done.text
    assert done.json()["status"] == "done"
    assert back.status_code == 200, back.text
    assert back.json()["status"] == "new"
    # Прежних решений по заявке больше нет: значения нет в схеме.
    assert invalid.status_code == 422, invalid.text


async def test_editor_reads_but_admin_changes_status(
    client: AsyncClient, superadmin: dict, session_factory
) -> None:
    workspace, assistant, lead_id = await setup(client, superadmin, session_factory)
    editor = await register_and_login(client, email="editor-api-leads@example.com")
    await add_member(
        client,
        owner_token=superadmin["token"],
        workspace_id=workspace["id"],
        user=editor,
        role="editor",
    )
    editor_headers = auth_headers(editor["token"])

    listed = await client.get(leads_url(workspace, assistant), headers=editor_headers)
    shown = await client.get(leads_url(workspace, assistant, f"/{lead_id}"), headers=editor_headers)
    resend = await client.post(
        leads_url(workspace, assistant, f"/{lead_id}/resend"), headers=editor_headers
    )
    patched = await client.patch(
        leads_url(workspace, assistant, f"/{lead_id}"),
        json={"status": "done"},
        headers=editor_headers,
    )

    assert listed.status_code == 200, listed.text
    assert shown.status_code == 200, shown.text
    assert resend.status_code == 403, resend.text
    assert patched.status_code == 403, patched.text

    processed = await client.patch(
        leads_url(workspace, assistant, f"/{lead_id}"),
        json={"status": "done"},
        headers=auth_headers(superadmin["token"]),
    )
    assert processed.status_code == 200, processed.text
    assert processed.json()["status"] == "done"


async def test_foreign_workspace_is_forbidden(
    client: AsyncClient, superadmin: dict, session_factory
) -> None:
    workspace, assistant, _ = await setup(client, superadmin, session_factory)
    outsider = await register_and_login(client, email="outsider-leads@example.com")

    response = await client.get(
        leads_url(workspace, assistant), headers=auth_headers(outsider["token"])
    )

    assert response.status_code == 403, response.text
