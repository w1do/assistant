"""Кнопки карточки заявки: подтверждение, отклонение и отказ не-администратору."""

from uuid import UUID

import pytest
from httpx import AsyncClient
from sqlalchemy import select

from app.core.config import get_settings
from app.modules.assistants.models import Assistant
from app.modules.leads.delivery import (
    LEAD_ALREADY_DECIDED_ANSWER,
    LEAD_CONFIRMED_CLIENT,
    LEAD_DECLINED_CLIENT,
    LEAD_NOT_ADMIN_ANSWER,
)
from app.modules.leads.models import Lead
from app.shared.enums import LeadStatus
from tests.conftest import VALID_BOT_TOKEN, create_assistant, create_workspace

SECRET_HEADER = "X-Telegram-Bot-Api-Secret-Token"
CLIENT_ID = 777
ADMIN_ID = 333
CARD_TITLE = "Новая заявка"


@pytest.fixture(autouse=True)
def lead_env(monkeypatch) -> None:
    monkeypatch.setenv("TELEGRAM_WEBHOOK_BASE_URL", "https://panel.test")
    monkeypatch.setenv("OPENCODE_GO_BASE_URL", "https://llm.test/v1")
    monkeypatch.setenv("OPENCODE_GO_API_KEY", "global-key")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


async def setup_assistant(
    client: AsyncClient, superadmin: dict, session_factory
) -> tuple[dict, dict, str]:
    workspace = await create_workspace(client, superadmin["token"], "Заявки callback")
    assistant = await create_assistant(
        client,
        superadmin["token"],
        workspace["id"],
        name="Помощник",
        bot_token=VALID_BOT_TOKEN,
        admin_ids=[ADMIN_ID],
    )
    async with session_factory() as session:
        stored = await session.get(Assistant, UUID(assistant["id"]))
        secret = stored.webhook_secret
    return workspace, assistant, secret


async def make_lead(
    session_factory, *, assistant: dict, workspace: dict, external_user_id: int = CLIENT_ID
) -> UUID:
    async with session_factory() as session:
        lead = Lead(
            workspace_id=UUID(workspace["id"]),
            assistant_id=UUID(assistant["id"]),
            channel="telegram",
            external_user_id=str(external_user_id),
            source="chat",
            client_name="Иван",
            contact="+7 999 000-00-00",
            service="Стрижка",
        )
        session.add(lead)
        await session.commit()
        return lead.id


async def press(
    client: AsyncClient,
    assistant_id: str,
    secret: str,
    *,
    data: str,
    user_id: int,
    update_id: int = 1,
):
    update = {
        "update_id": update_id,
        "callback_query": {
            "id": f"callback-{update_id}",
            "from": {"id": user_id, "is_bot": False, "username": f"user{user_id}"},
            "message": {"message_id": 500, "chat": {"id": user_id, "type": "private"}},
            "data": data,
        },
    }
    return await client.post(
        f"/api/v1/telegram/webhook/{assistant_id}",
        json=update,
        headers={SECRET_HEADER: secret},
    )


async def load_lead(session_factory, lead_id: UUID) -> Lead:
    async with session_factory() as session:
        return await session.get(Lead, lead_id)


def answers(telegram) -> list[str]:
    return [
        str(payload.get("text"))
        for method, payload in telegram.calls
        if method == "answerCallbackQuery" and payload.get("text")
    ]


async def test_approve_updates_lead_edits_card_and_notifies_client(
    client: AsyncClient, superadmin: dict, session_factory, telegram
) -> None:
    workspace, assistant, secret = await setup_assistant(client, superadmin, session_factory)
    lead_id = await make_lead(session_factory, assistant=assistant, workspace=workspace)

    await press(
        client,
        assistant["id"],
        secret,
        data=f"lead:appr:{lead_id}",
        user_id=ADMIN_ID,
    )

    lead = await load_lead(session_factory, lead_id)
    assert lead.status == LeadStatus.CONFIRMED
    assert lead.decided_by == ADMIN_ID
    edits = [payload for method, payload in telegram.calls if method == "editMessageText"]
    assert len(edits) == 1
    assert "Заявка подтверждена" in str(edits[0]["text"])
    assert edits[0]["reply_markup"] == {"inline_keyboard": []}
    assert LEAD_CONFIRMED_CLIENT in telegram.messages_to(CLIENT_ID)


async def test_decline_notifies_client(
    client: AsyncClient, superadmin: dict, session_factory, telegram
) -> None:
    workspace, assistant, secret = await setup_assistant(client, superadmin, session_factory)
    lead_id = await make_lead(session_factory, assistant=assistant, workspace=workspace)

    await press(
        client,
        assistant["id"],
        secret,
        data=f"lead:decl:{lead_id}",
        user_id=ADMIN_ID,
    )

    lead = await load_lead(session_factory, lead_id)
    assert lead.status == LeadStatus.DECLINED
    assert lead.decided_by == ADMIN_ID
    assert LEAD_DECLINED_CLIENT in telegram.messages_to(CLIENT_ID)


async def test_repeated_press_keeps_decision(
    client: AsyncClient, superadmin: dict, session_factory, telegram
) -> None:
    workspace, assistant, secret = await setup_assistant(client, superadmin, session_factory)
    lead_id = await make_lead(session_factory, assistant=assistant, workspace=workspace)
    await press(client, assistant["id"], secret, data=f"lead:appr:{lead_id}", user_id=ADMIN_ID)

    await press(
        client,
        assistant["id"],
        secret,
        data=f"lead:decl:{lead_id}",
        user_id=ADMIN_ID,
        update_id=2,
    )

    lead = await load_lead(session_factory, lead_id)
    assert lead.status == LeadStatus.CONFIRMED
    assert answers(telegram)[-1] == LEAD_ALREADY_DECIDED_ANSWER


async def test_non_admin_cannot_decide(
    client: AsyncClient, superadmin: dict, session_factory, telegram
) -> None:
    workspace, assistant, secret = await setup_assistant(client, superadmin, session_factory)
    lead_id = await make_lead(session_factory, assistant=assistant, workspace=workspace)

    await press(
        client,
        assistant["id"],
        secret,
        data=f"lead:appr:{lead_id}",
        user_id=CLIENT_ID,
    )

    lead = await load_lead(session_factory, lead_id)
    assert lead.status == LeadStatus.NEW
    assert lead.decided_by is None
    assert answers(telegram) == [LEAD_NOT_ADMIN_ANSWER]
    assert not [payload for method, payload in telegram.calls if method == "editMessageText"]


async def test_card_shows_buttons_after_delivery(
    client: AsyncClient, superadmin: dict, session_factory, telegram, chat
) -> None:
    """Карточка доставляется с кнопками решения, а не только текстом."""
    from app.shared.llm.base import ToolCall

    _workspace, assistant, secret = await setup_assistant(client, superadmin, session_factory)
    chat.tool_calls = [
        ToolCall(
            name="create_lead",
            arguments={"service": "Стрижка", "contact": "+7 999 000-00-00"},
        )
    ]
    await client.post(
        f"/api/v1/telegram/webhook/{assistant['id']}",
        json={
            "update_id": 1,
            "message": {
                "message_id": 1,
                "from": {"id": CLIENT_ID, "is_bot": False, "first_name": "Иван"},
                "chat": {"id": CLIENT_ID, "type": "private"},
                "date": 1,
                "text": "Хочу записаться",
            },
        },
        headers={SECRET_HEADER: secret},
    )
    async with session_factory() as session:
        lead = await session.scalar(select(Lead).where(Lead.assistant_id == UUID(assistant["id"])))
    card = next(
        payload
        for method, payload in telegram.calls
        if method == "sendMessage"
        and payload.get("chat_id") == ADMIN_ID
        and CARD_TITLE in str(payload.get("text"))
    )
    button = card["reply_markup"]["inline_keyboard"][0][0]
    assert button["callback_data"] == f"lead:appr:{lead.id}"

    await press(
        client,
        assistant["id"],
        secret,
        data=button["callback_data"],
        user_id=ADMIN_ID,
        update_id=2,
    )
    assert (await load_lead(session_factory, lead.id)).status == LeadStatus.CONFIRMED
