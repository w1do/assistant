"""Сценарий собирает заявку: ядровая строка `leads`, карточка админам и честный текст."""

from uuid import UUID

import pytest
from httpx import AsyncClient
from sqlalchemy import select

from app.core.config import get_settings
from app.modules.assistants.models import Assistant
from app.modules.chat.prompts import LEAD_NOT_DELIVERED_REPLY
from app.modules.leads.models import Lead
from app.modules.scenarios.models import (
    Scenario,
    ScenarioActivation,
    ScenarioVersion,
)
from app.shared.enums import LeadDeliveryStatus, LeadSource, ScenarioStatus
from tests.conftest import VALID_BOT_TOKEN, create_assistant, create_workspace

SECRET_HEADER = "X-Telegram-Bot-Api-Secret-Token"
CHAT_ID = 777
ADMIN_ID = 333
TRIGGER = "заявка"
CONTACT_TEXT = "Иван, +7 999 000-00-00"
CONTACT_PROMPT = "Оставьте контакт, и администратор свяжется с вами."
SENT_TEXT = "Спасибо! Заявка отправлена администратору."


@pytest.fixture(autouse=True)
def lead_env(monkeypatch) -> None:
    monkeypatch.setenv("TELEGRAM_WEBHOOK_BASE_URL", "https://panel.test")
    monkeypatch.setenv("OPENCODE_GO_BASE_URL", "https://llm.test/v1")
    monkeypatch.setenv("OPENCODE_GO_API_KEY", "global-key")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def node(node_id: str, text: str, *, action: str = "none") -> dict:
    return {
        "id": node_id,
        "type": "message",
        "text": text,
        "buttons": [],
        "action": {"kind": action},
        "position": {"x": 0, "y": 0},
    }


def collect_graph() -> dict:
    """Стартовая нода собирает контакт, следующая сообщает об отправке заявки."""
    return {
        "nodes": [
            node("phone", CONTACT_PROMPT, action="collect_lead"),
            node("done", SENT_TEXT),
        ],
        "edges": [
            {
                "id": "e-done",
                "source": "phone",
                "target": "done",
                "mode": "await_input",
                "condition": {},
            }
        ],
        "meta": {"schema_version": "1", "start_node_id": "phone"},
    }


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
    client: AsyncClient, superadmin: dict, session_factory
) -> tuple[dict, dict, str]:
    workspace = await create_workspace(client, superadmin["token"], "Заявки сценария")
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


async def add_scenario(session_factory, *, workspace: dict, assistant: dict) -> UUID:
    async with session_factory() as session:
        scenario = Scenario(
            workspace_id=UUID(workspace["id"]),
            name="Заявка",
            status=ScenarioStatus.PUBLISHED,
            current_version=1,
            triggers=[TRIGGER],
        )
        session.add(scenario)
        await session.flush()
        session.add(
            ScenarioVersion(
                scenario_id=scenario.id,
                workspace_id=UUID(workspace["id"]),
                version_number=1,
                graph=collect_graph(),
            )
        )
        session.add(
            ScenarioActivation(
                workspace_id=UUID(workspace["id"]),
                assistant_id=UUID(assistant["id"]),
                scenario_id=scenario.id,
                position=0,
                is_enabled=True,
            )
        )
        await session.commit()
        return scenario.id


async def post_update(client: AsyncClient, assistant_id: str, secret: str, update: dict) -> None:
    response = await client.post(
        f"/api/v1/telegram/webhook/{assistant_id}",
        json=update,
        headers={SECRET_HEADER: secret},
    )
    assert response.status_code == 200, response.text


async def collect_contact(
    client: AsyncClient, superadmin: dict, session_factory, telegram
) -> tuple[dict, UUID]:
    workspace, assistant, secret = await setup_assistant(client, superadmin, session_factory)
    await add_scenario(session_factory, workspace=workspace, assistant=assistant)
    await post_update(client, assistant["id"], secret, make_update(1, text=TRIGGER))
    await post_update(client, assistant["id"], secret, make_update(2, text=CONTACT_TEXT))
    async with session_factory() as session:
        lead = await session.scalar(select(Lead).where(Lead.assistant_id == UUID(assistant["id"])))
    return assistant, lead.id if lead is not None else UUID(int=0)


async def test_scenario_creates_lead_with_card(
    client: AsyncClient, superadmin: dict, session_factory, telegram
) -> None:
    _assistant, lead_id = await collect_contact(client, superadmin, session_factory, telegram)

    assert str(lead_id) != str(UUID(int=0))
    async with session_factory() as session:
        lead = await session.get(Lead, lead_id)
    assert lead is not None
    assert lead.source == LeadSource.SCENARIO
    assert lead.contact == CONTACT_TEXT
    assert lead.details == {"phone": CONTACT_TEXT}
    assert lead.delivery_status == LeadDeliveryStatus.DELIVERED
    assert lead.delivered_count == 1

    cards = [
        payload
        for method, payload in telegram.calls
        if method == "sendMessage" and payload.get("chat_id") == ADMIN_ID
    ]
    [card] = cards
    assert "Новая заявка" in str(card["text"])
    assert CONTACT_TEXT in str(card["text"])
    # Карточка информационная: решение по заявке принимают в панели, кнопок нет.
    assert "reply_markup" not in card
    # Доставка удалась — сценарий говорит об отправке, и это правда.
    assert telegram.messages_to(CHAT_ID)[-1] == SENT_TEXT


async def test_scenario_claim_is_corrected_when_delivery_fails(
    client: AsyncClient, superadmin: dict, session_factory, telegram
) -> None:
    telegram.failing_chat_ids.add(ADMIN_ID)

    _, lead_id = await collect_contact(client, superadmin, session_factory, telegram)

    async with session_factory() as session:
        lead = await session.get(Lead, lead_id)
    assert lead is not None
    assert lead.delivery_status == LeadDeliveryStatus.FAILED
    assert lead.delivered_count == 0
    messages = telegram.messages_to(CHAT_ID)
    assert LEAD_NOT_DELIVERED_REPLY in messages[-1]
    assert "передана" not in messages[-1].lower()
    assert all(SENT_TEXT not in text for text in messages)
