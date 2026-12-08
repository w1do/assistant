"""Заявки из свободного диалога: инструмент create_lead, доставка карточки и guard."""

from uuid import UUID

import pytest
from httpx import AsyncClient
from sqlalchemy import select

from app.core.config import get_settings
from app.modules.assistants.models import Assistant
from app.modules.chat.prompts import (
    LEAD_ASK_DETAILS_REPLY,
    LEAD_DELIVERED_REPLY,
    LEAD_NOT_DELIVERED_REPLY,
)
from app.modules.leads.models import Lead
from app.shared.enums import Channel, LeadDeliveryStatus, LeadSource, LeadStatus
from app.shared.llm.base import ToolCall
from tests.conftest import (
    VALID_BOT_TOKEN,
    auth_headers,
    create_assistant,
    create_workspace,
)

SECRET_HEADER = "X-Telegram-Bot-Api-Secret-Token"
CHAT_ID = 777
ADMIN_ID = 333
SECOND_ADMIN_ID = 444
CARD_TITLE = "Новая заявка"
LEAD_ARGUMENTS = {
    "client_name": "Иван",
    "contact": "+7 999 000-00-00",
    "service": "Стрижка",
    "preferred_time": "завтра после обеда",
    "comment": "Первый раз",
}


@pytest.fixture(autouse=True)
def lead_env(monkeypatch) -> None:
    monkeypatch.setenv("TELEGRAM_WEBHOOK_BASE_URL", "https://panel.test")
    monkeypatch.setenv("OPENCODE_GO_BASE_URL", "https://llm.test/v1")
    monkeypatch.setenv("OPENCODE_GO_API_KEY", "global-key")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def make_update(update_id: int, *, text: str) -> dict:
    return {
        "update_id": update_id,
        "message": {
            "message_id": update_id,
            "from": {
                "id": CHAT_ID,
                "is_bot": False,
                "username": "client",
                "first_name": "Иван",
                "language_code": "ru",
            },
            "chat": {"id": CHAT_ID, "type": "private"},
            "date": 1,
            "text": text,
        },
    }


async def setup_assistant(
    client: AsyncClient,
    superadmin: dict,
    session_factory,
    *,
    admin_ids: tuple[int, ...] = (ADMIN_ID,),
) -> tuple[dict, dict, str]:
    workspace = await create_workspace(client, superadmin["token"], "Заявки чата")
    assistant = await create_assistant(
        client,
        superadmin["token"],
        workspace["id"],
        name="Помощник",
        bot_token=VALID_BOT_TOKEN,
        admin_ids=list(admin_ids),
    )
    async with session_factory() as session:
        stored = await session.get(Assistant, UUID(assistant["id"]))
        secret = stored.webhook_secret
    return workspace, assistant, secret


async def post_update(client: AsyncClient, assistant_id: str, secret: str, update: dict):
    return await client.post(
        f"/api/v1/telegram/webhook/{assistant_id}",
        json=update,
        headers={SECRET_HEADER: secret},
    )


async def stored_leads(session_factory, assistant: dict) -> list[Lead]:
    async with session_factory() as session:
        rows = await session.scalars(select(Lead).where(Lead.assistant_id == UUID(assistant["id"])))
        return list(rows.all())


def send_payloads(telegram, chat_id: int) -> list[dict]:
    return [
        payload
        for method, payload in telegram.calls
        if method == "sendMessage" and payload.get("chat_id") == chat_id
    ]


def lead_cards(telegram, chat_id: int) -> list[dict]:
    return [payload for payload in send_payloads(telegram, chat_id) if CARD_TITLE in str(payload)]


async def test_tool_call_creates_lead_and_delivers_card(
    client: AsyncClient,
    superadmin: dict,
    session_factory,
    telegram,
    chat,
) -> None:
    _, assistant, secret = await setup_assistant(client, superadmin, session_factory)
    chat.tool_calls = [ToolCall(name="create_lead", arguments=dict(LEAD_ARGUMENTS))]

    await post_update(client, assistant["id"], secret, make_update(1, text="Хочу записаться"))

    # Модели передан инструмент заявки, а не просто свободный текст.
    assert chat.tools[0][0]["function"]["name"] == "create_lead"
    assert telegram.messages_to(CHAT_ID) == [LEAD_DELIVERED_REPLY]

    [card] = lead_cards(telegram, ADMIN_ID)
    assert LEAD_ARGUMENTS["contact"] in str(card["text"])
    assert LEAD_ARGUMENTS["service"] in str(card["text"])
    buttons = card["reply_markup"]["inline_keyboard"][0]
    assert [button["text"] for button in buttons] == ["✅ Подтвердить", "❌ Отклонить"]
    assert buttons[0]["callback_data"].startswith("lead:appr:")
    assert buttons[1]["callback_data"].startswith("lead:decl:")
    assert all(len(button["callback_data"]) <= 64 for button in buttons)

    [lead] = await stored_leads(session_factory, assistant)
    assert lead.status == LeadStatus.NEW
    assert lead.source == LeadSource.CHAT
    assert lead.channel == Channel.TELEGRAM
    assert lead.external_user_id == str(CHAT_ID)
    assert lead.client_name == "Иван"
    assert lead.service == "Стрижка"
    assert lead.delivery_status == LeadDeliveryStatus.DELIVERED
    assert lead.delivered_count == 1
    assert lead.delivery_errors == []
    assert lead.delivered_at is not None
    assert buttons[0]["callback_data"] == f"lead:appr:{lead.id}"


async def test_tool_call_without_contact_asks_client(
    client: AsyncClient,
    superadmin: dict,
    session_factory,
    telegram,
    chat,
) -> None:
    _, assistant, secret = await setup_assistant(client, superadmin, session_factory)
    chat.tool_calls = [ToolCall(name="create_lead", arguments={"service": "Стрижка"})]

    await post_update(client, assistant["id"], secret, make_update(1, text="Хочу записаться"))

    assert telegram.messages_to(CHAT_ID) == [LEAD_ASK_DETAILS_REPLY]
    assert lead_cards(telegram, ADMIN_ID) == []
    assert await stored_leads(session_factory, assistant) == []


async def test_partial_delivery_counts_as_handed_over(
    client: AsyncClient,
    superadmin: dict,
    session_factory,
    telegram,
    chat,
) -> None:
    _, assistant, secret = await setup_assistant(
        client, superadmin, session_factory, admin_ids=(ADMIN_ID, SECOND_ADMIN_ID)
    )
    telegram.failing_chat_ids.add(SECOND_ADMIN_ID)
    chat.tool_calls = [ToolCall(name="create_lead", arguments=dict(LEAD_ARGUMENTS))]

    await post_update(client, assistant["id"], secret, make_update(1, text="Хочу записаться"))

    [lead] = await stored_leads(session_factory, assistant)
    assert lead.delivery_status == LeadDeliveryStatus.PARTIAL
    assert lead.delivered_count == 1
    assert [error["chat_id"] for error in lead.delivery_errors] == [SECOND_ADMIN_ID]
    assert "chat not found" in lead.delivery_errors[0]["error"]
    [card] = lead_cards(telegram, ADMIN_ID)
    assert "lead:appr:" in str(card["reply_markup"])
    assert telegram.messages_to(CHAT_ID) == [LEAD_DELIVERED_REPLY]


async def test_all_admins_failed_promises_panel_only(
    client: AsyncClient,
    superadmin: dict,
    session_factory,
    telegram,
    chat,
) -> None:
    _, assistant, secret = await setup_assistant(client, superadmin, session_factory)
    telegram.failing_chat_ids.add(ADMIN_ID)
    chat.tool_calls = [ToolCall(name="create_lead", arguments=dict(LEAD_ARGUMENTS))]

    await post_update(client, assistant["id"], secret, make_update(1, text="Хочу записаться"))

    [lead] = await stored_leads(session_factory, assistant)
    assert lead.delivery_status == LeadDeliveryStatus.FAILED
    assert lead.delivered_count == 0
    assert lead.delivered_at is None
    [client_text] = telegram.messages_to(CHAT_ID)
    assert client_text == LEAD_NOT_DELIVERED_REPLY
    assert "передана" not in client_text


async def test_assistant_without_admins_marks_no_admins(
    client: AsyncClient,
    superadmin: dict,
    session_factory,
    telegram,
    chat,
) -> None:
    _, assistant, secret = await setup_assistant(client, superadmin, session_factory, admin_ids=())
    chat.tool_calls = [ToolCall(name="create_lead", arguments=dict(LEAD_ARGUMENTS))]

    await post_update(client, assistant["id"], secret, make_update(1, text="Хочу записаться"))

    [lead] = await stored_leads(session_factory, assistant)
    assert lead.delivery_status == LeadDeliveryStatus.NO_ADMINS
    assert lead.delivered_count == 0
    assert lead.delivery_errors[0]["chat_id"] is None
    assert telegram.messages_to(CHAT_ID) == [LEAD_NOT_DELIVERED_REPLY]


async def test_escalation_cooldown_does_not_muffle_lead(
    client: AsyncClient,
    superadmin: dict,
    session_factory,
    telegram,
    chat,
    cache,
) -> None:
    _, assistant, secret = await setup_assistant(client, superadmin, session_factory)
    await cache.set(f"escalation:{UUID(assistant['id'])}:{CHAT_ID}", "1", 600)
    chat.tool_calls = [ToolCall(name="create_lead", arguments=dict(LEAD_ARGUMENTS))]

    await post_update(client, assistant["id"], secret, make_update(1, text="Хочу записаться"))

    assert lead_cards(telegram, ADMIN_ID)
    [lead] = await stored_leads(session_factory, assistant)
    assert lead.delivery_status == LeadDeliveryStatus.DELIVERED


async def test_same_lead_twice_is_not_sent_twice(
    client: AsyncClient,
    superadmin: dict,
    session_factory,
    telegram,
    chat,
) -> None:
    _, assistant, secret = await setup_assistant(client, superadmin, session_factory)
    chat.tool_calls = [ToolCall(name="create_lead", arguments=dict(LEAD_ARGUMENTS))]

    await post_update(client, assistant["id"], secret, make_update(1, text="Хочу записаться"))
    await post_update(client, assistant["id"], secret, make_update(2, text="Хочу записаться"))

    assert len(await stored_leads(session_factory, assistant)) == 1
    assert len(lead_cards(telegram, ADMIN_ID)) == 1
    assert telegram.messages_to(CHAT_ID) == [LEAD_DELIVERED_REPLY, LEAD_DELIVERED_REPLY]


async def test_guard_replaces_claim_without_tool_call(
    client: AsyncClient,
    superadmin: dict,
    session_factory,
    telegram,
    chat,
) -> None:
    _, assistant, secret = await setup_assistant(client, superadmin, session_factory)
    chat.answer = "Передал вашу заявку администратору — он свяжется с вами."

    await post_update(client, assistant["id"], secret, make_update(1, text="Хочу записаться"))

    assert telegram.messages_to(CHAT_ID) == [LEAD_ASK_DETAILS_REPLY]
    assert lead_cards(telegram, ADMIN_ID) == []
    assert await stored_leads(session_factory, assistant) == []


async def test_guard_keeps_process_description(
    client: AsyncClient,
    superadmin: dict,
    session_factory,
    telegram,
    chat,
) -> None:
    _, assistant, secret = await setup_assistant(client, superadmin, session_factory)
    answer = "После записи администратор подтвердит время."
    chat.answer = answer

    await post_update(client, assistant["id"], secret, make_update(1, text="Как записаться?"))

    assert telegram.messages_to(CHAT_ID) == [answer]


async def test_panel_test_chat_saves_lead_without_admin_card(
    client: AsyncClient,
    superadmin: dict,
    session_factory,
    telegram,
    chat,
) -> None:
    workspace, assistant, _ = await setup_assistant(client, superadmin, session_factory)
    chat.tool_calls = [ToolCall(name="create_lead", arguments=dict(LEAD_ARGUMENTS))]

    response = await client.post(
        f"/api/v1/workspaces/{workspace['id']}/assistants/{assistant['id']}/test-chat",
        json={"message": "Хочу записаться"},
        headers=auth_headers(superadmin["token"]),
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["answer"] == LEAD_NOT_DELIVERED_REPLY
    assert body["lead_id"]
    [lead] = await stored_leads(session_factory, assistant)
    assert str(lead.id) == body["lead_id"]
    # Тест-чат не тревожит администраторов: карточка ждёт отправки из панели.
    assert lead.channel == Channel.API
    assert lead.delivery_status == LeadDeliveryStatus.PENDING
    assert lead.delivered_count == 0
    assert lead.external_user_id == f"panel:{superadmin['id']}"
    assert lead_cards(telegram, ADMIN_ID) == []
