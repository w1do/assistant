"""Публичный API ассистента: синхронный ответ, каналы, списание, задачи и логи."""

from datetime import timedelta
from uuid import UUID, uuid4

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import get_settings
from app.core.errors import LLMProviderError
from app.modules.assistants.models import Assistant
from app.modules.billing.models import BalanceTransaction
from app.modules.chat.models import Conversation, Message, RequestLog
from app.modules.scenarios.models import (
    Scenario,
    ScenarioActivation,
    ScenarioVersion,
)
from app.shared.enums import (
    BalanceTransactionKind,
    Channel,
    MessageRole,
    RequestStatus,
    ScenarioStatus,
)
from app.shared.time import utcnow
from tests.conftest import (
    VALID_BOT_TOKEN,
    auth_headers,
    create_api_key,
    create_assistant,
    create_workspace,
    top_up_balance,
)

SECRET_HEADER = "X-Telegram-Bot-Api-Secret-Token"
CHAT_ID = 555


@pytest.fixture(autouse=True)
def public_api_env(monkeypatch) -> None:
    monkeypatch.setenv("OPENCODE_GO_BASE_URL", "https://llm.test/v1")
    monkeypatch.setenv("OPENCODE_GO_API_KEY", "global-key")
    monkeypatch.setenv("TELEGRAM_WEBHOOK_BASE_URL", "https://panel.test")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


async def setup_api(
    client: AsyncClient,
    superadmin: dict,
    *,
    name: str = "Публичный API",
    balance_minor: int = 0,
    bot_token: str | None = None,
) -> tuple[dict, dict, dict[str, str]]:
    workspace = await create_workspace(client, superadmin["token"], name)
    assistant = await create_assistant(
        client, superadmin["token"], workspace["id"], bot_token=bot_token
    )
    if balance_minor:
        await top_up_balance(
            client,
            superadmin["token"],
            workspace["id"],
            amount_minor=balance_minor,
        )
    created = await create_api_key(client, superadmin["token"], workspace["id"], assistant["id"])
    return workspace, assistant, auth_headers(created["key"])


def query_payload(
    assistant_id: str,
    message: str = "Сколько идёт доставка?",
    *,
    external_user_id: str = "avito-user-1",
    channel: str = "api",
) -> dict:
    return {
        "assistant_id": assistant_id,
        "message": message,
        "external_user_id": external_user_id,
        "channel": channel,
    }


async def test_sync_query_answers_and_keeps_history(
    client: AsyncClient,
    superadmin: dict,
    session_factory: async_sessionmaker[AsyncSession],
    chat,
) -> None:
    _, assistant, headers = await setup_api(client, superadmin)
    chat.answer = "Доставка занимает 2–5 дней."

    response = await client.post(
        "/api/v1/public/assistant/query",
        json=query_payload(assistant["id"]),
        headers=headers,
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["text"] == "Доставка занимает 2–5 дней."
    assert body["buttons"] == []
    assert body["links"] == []
    assert body["actions"] == []
    assert body["scenario_id"] is None
    assert body["fallback"] is False

    await client.post(
        "/api/v1/public/assistant/query",
        json=query_payload(assistant["id"], "А в Казань?"),
        headers=headers,
    )
    history = [item["content"] for item in chat.messages[-1]]
    assert "Сколько идёт доставка?" in history
    assert "Доставка занимает 2–5 дней." in history

    async with session_factory() as session:
        conversation = await session.scalar(select(Conversation))
        messages = list(
            (
                await session.scalars(
                    select(Message).order_by(Message.created_at.asc(), Message.id.asc())
                )
            ).all()
        )
        log = await session.scalar(select(RequestLog))
    assert conversation is not None
    assert conversation.channel == Channel.API
    assert conversation.external_user_id == "avito-user-1"
    assert [message.role for message in messages] == [
        MessageRole.USER,
        MessageRole.ASSISTANT,
        MessageRole.USER,
        MessageRole.ASSISTANT,
    ]
    assert all(message.channel == Channel.API for message in messages)
    assert log is not None
    assert log.status == RequestStatus.SUCCEEDED
    assert log.channel == Channel.API
    assert log.duration_ms is not None


async def test_channels_and_users_have_separate_dialogs(
    client: AsyncClient, superadmin: dict, session_factory: async_sessionmaker[AsyncSession]
) -> None:
    _, assistant, headers = await setup_api(client, superadmin)

    for external_user_id, channel in (
        ("avito-user-1", "avito"),
        ("avito-user-2", "avito"),
        ("max-user-1", "max"),
    ):
        response = await client.post(
            "/api/v1/public/assistant/query",
            json=query_payload(assistant["id"], external_user_id=external_user_id, channel=channel),
            headers=headers,
        )
        assert response.status_code == 200, response.text

    async with session_factory() as session:
        rows = list(
            (
                await session.scalars(
                    select(Conversation).order_by(Conversation.external_user_id.asc())
                )
            ).all()
        )
    assert [(conversation.channel, conversation.external_user_id) for conversation in rows] == [
        (Channel.AVITO, "avito-user-1"),
        (Channel.AVITO, "avito-user-2"),
        (Channel.MAX, "max-user-1"),
    ]


async def test_zero_balance_returns_402_without_llm_call(
    client: AsyncClient,
    superadmin: dict,
    session_factory: async_sessionmaker[AsyncSession],
    chat,
    billing_enforced,
) -> None:
    _, assistant, headers = await setup_api(client, superadmin)

    response = await client.post(
        "/api/v1/public/assistant/query",
        json=query_payload(assistant["id"]),
        headers=headers,
    )

    assert response.status_code == 402, response.text
    assert response.json()["error"]["code"] == "insufficient_funds"
    assert chat.messages == []
    async with session_factory() as session:
        assert await session.scalar(select(Message)) is None
        log = await session.scalar(select(RequestLog))
    assert log is not None
    assert log.status == RequestStatus.FAILED
    assert log.error_code == "insufficient_funds"


async def test_successful_answer_is_charged(
    client: AsyncClient,
    superadmin: dict,
    session_factory: async_sessionmaker[AsyncSession],
    billing_enforced,
) -> None:
    workspace, assistant, headers = await setup_api(client, superadmin, balance_minor=1000)

    response = await client.post(
        "/api/v1/public/assistant/query",
        json=query_payload(assistant["id"]),
        headers=headers,
    )
    assert response.status_code == 200, response.text

    billing = await client.get(
        f"/api/v1/workspaces/{workspace['id']}/billing",
        headers=auth_headers(superadmin["token"]),
    )
    assert billing.status_code == 200, billing.text
    assert billing.json()["balance_minor"] == 990
    assert billing.json()["request_price_minor"] == 10

    async with session_factory() as session:
        [charge] = list(
            (
                await session.scalars(
                    select(BalanceTransaction).where(
                        BalanceTransaction.kind == BalanceTransactionKind.CHARGE
                    )
                )
            ).all()
        )
        log = await session.scalar(select(RequestLog))
    assert charge.amount_minor == -10
    assert charge.balance_after_minor == 990
    assert charge.base_price_minor == 10
    assert charge.price_minor == 10
    assert log is not None
    assert log.charged_minor == 10
    assert log.status == RequestStatus.SUCCEEDED


async def test_failed_generation_is_not_charged(
    client: AsyncClient,
    superadmin: dict,
    session_factory: async_sessionmaker[AsyncSession],
    chat,
    billing_enforced,
) -> None:
    workspace, assistant, headers = await setup_api(client, superadmin, balance_minor=1000)
    chat.error = LLMProviderError("provider down")

    response = await client.post(
        "/api/v1/public/assistant/query",
        json=query_payload(assistant["id"]),
        headers=headers,
    )

    assert response.status_code == 502, response.text
    assert response.json()["error"]["code"] == "llm_provider_error"
    billing = await client.get(
        f"/api/v1/workspaces/{workspace['id']}/billing",
        headers=auth_headers(superadmin["token"]),
    )
    assert billing.json()["balance_minor"] == 1000
    async with session_factory() as session:
        charges = list(
            (
                await session.scalars(
                    select(BalanceTransaction).where(
                        BalanceTransaction.kind == BalanceTransactionKind.CHARGE
                    )
                )
            ).all()
        )
        log = await session.scalar(select(RequestLog))
    assert charges == []
    assert log is not None
    assert log.status == RequestStatus.FAILED
    assert log.error_code == "llm_provider_error"
    assert log.charged_minor == 0


def node(node_id: str, text: str, *, buttons: list[dict] | None = None) -> dict:
    return {
        "id": node_id,
        "type": "message",
        "text": text,
        "buttons": buttons or [],
        "action": {"kind": "none"},
        "position": {"x": 0, "y": 0},
    }


def greeting_graph() -> dict:
    return {
        "nodes": [
            node(
                "start",
                "Здравствуйте! Чем помочь?",
                buttons=[
                    {"id": "price", "label": "Цена"},
                    {"id": "human", "label": "Оператор"},
                ],
            ),
            node("price", "Доставка 300 ₽, подробнее: https://example.ru/delivery"),
            node("human", "Передаю диалог оператору."),
        ],
        "edges": [
            {
                "id": "e-price",
                "source": "start",
                "target": "price",
                "mode": "await_input",
                "condition": {"button_id": "price"},
            },
            {
                "id": "e-human",
                "source": "start",
                "target": "human",
                "mode": "await_input",
                "condition": {"button_id": "human"},
            },
        ],
        "meta": {"schema_version": "1", "start_node_id": "start"},
    }


async def add_scenario(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    workspace: dict,
    assistant: dict,
    graph: dict,
    triggers: list[str],
) -> UUID:
    async with session_factory() as session:
        scenario = Scenario(
            workspace_id=UUID(workspace["id"]),
            name="Доставка",
            status=ScenarioStatus.PUBLISHED,
            current_version=1,
            triggers=triggers,
        )
        session.add(scenario)
        await session.flush()
        session.add(
            ScenarioVersion(
                scenario_id=scenario.id,
                workspace_id=UUID(workspace["id"]),
                version_number=1,
                graph=graph,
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


async def test_scenario_reply_has_buttons_links_and_actions(
    client: AsyncClient,
    superadmin: dict,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    workspace, assistant, headers = await setup_api(client, superadmin)
    scenario_id = await add_scenario(
        session_factory,
        workspace=workspace,
        assistant=assistant,
        graph=greeting_graph(),
        triggers=["доставка", "привет"],
    )

    first = await client.post(
        "/api/v1/public/assistant/query",
        json=query_payload(assistant["id"], "Привет"),
        headers=headers,
    )
    assert first.status_code == 200, first.text
    body = first.json()
    assert body["text"] == "Здравствуйте! Чем помочь?"
    assert body["buttons"] == [
        {"id": "price", "label": "Цена"},
        {"id": "human", "label": "Оператор"},
    ]
    assert body["scenario_id"] == str(scenario_id)
    assert body["node_id"] == "start"

    second = await client.post(
        "/api/v1/public/assistant/query",
        json=query_payload(assistant["id"], "Цена"),
        headers=headers,
    )
    assert second.status_code == 200, second.text
    assert second.json()["text"] == "Доставка 300 ₽, подробнее: https://example.ru/delivery"
    assert second.json()["links"] == [{"url": "https://example.ru/delivery"}]
    assert second.json()["buttons"] == []


async def test_async_task_is_polled_until_succeeded(
    client: AsyncClient,
    superadmin: dict,
    chat,
) -> None:
    _, assistant, headers = await setup_api(client, superadmin)
    chat.answer = "Ответ из задачи."

    accepted = await client.post(
        "/api/v1/public/assistant/tasks",
        json=query_payload(assistant["id"]),
        headers=headers,
    )
    assert accepted.status_code == 202, accepted.text
    accepted_body = accepted.json()
    assert accepted_body["status"] in {"pending", "succeeded"}

    status = await client.get(
        f"/api/v1/public/assistant/tasks/{accepted_body['task_id']}",
        headers=headers,
    )
    assert status.status_code == 200, status.text
    body = status.json()
    assert body["status"] == "succeeded"
    assert body["reply"]["text"] == "Ответ из задачи."


async def test_unknown_and_expired_task_return_404(
    client: AsyncClient,
    superadmin: dict,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    _, assistant, headers = await setup_api(client, superadmin)

    unknown = await client.get(
        f"/api/v1/public/assistant/tasks/{uuid4()}",
        headers=headers,
    )
    assert unknown.status_code == 404
    assert unknown.json()["error"]["code"] == "task_not_found"

    accepted = await client.post(
        "/api/v1/public/assistant/tasks",
        json=query_payload(assistant["id"]),
        headers=headers,
    )
    task_id = accepted.json()["task_id"]
    async with session_factory() as session:
        log = await session.get(RequestLog, UUID(task_id))
        assert log is not None
        log.created_at = utcnow() - timedelta(hours=2)
        await session.commit()

    expired = await client.get(
        f"/api/v1/public/assistant/tasks/{task_id}",
        headers=headers,
    )
    assert expired.status_code == 404
    assert expired.json()["error"]["code"] == "task_expired"


async def test_request_logs_filter_by_channel_and_status(
    client: AsyncClient,
    superadmin: dict,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    workspace, assistant, headers = await setup_api(client, superadmin, bot_token=VALID_BOT_TOKEN)
    await client.post(
        "/api/v1/public/assistant/query",
        json=query_payload(assistant["id"]),
        headers=headers,
    )

    async with session_factory() as session:
        stored = await session.get(Assistant, UUID(assistant["id"]))
        assert stored is not None
        secret = stored.webhook_secret
    update = {
        "update_id": 1,
        "message": {
            "message_id": 1,
            "from": {"id": CHAT_ID, "is_bot": False, "first_name": "Клиент"},
            "chat": {"id": CHAT_ID, "type": "private"},
            "date": 1,
            "text": "Есть ли доставка в Казань?",
        },
    }
    webhook = await client.post(
        f"/api/v1/telegram/webhook/{assistant['id']}",
        json=update,
        headers={SECRET_HEADER: secret},
    )
    assert webhook.status_code == 200, webhook.text

    base_path = f"/api/v1/workspaces/{workspace['id']}/assistants/{assistant['id']}/request-logs"
    all_logs = await client.get(base_path, headers=auth_headers(superadmin["token"]))
    assert all_logs.status_code == 200, all_logs.text
    assert len(all_logs.json()) == 2

    api_logs = await client.get(
        base_path, params={"channel": "api"}, headers=auth_headers(superadmin["token"])
    )
    assert [item["channel"] for item in api_logs.json()] == ["api"]

    telegram_logs = await client.get(
        base_path, params={"channel": "telegram"}, headers=auth_headers(superadmin["token"])
    )
    [telegram_log] = telegram_logs.json()
    assert telegram_log["question"] == "Есть ли доставка в Казань?"
    assert telegram_log["status"] == "succeeded"

    failed_logs = await client.get(
        base_path, params={"status": "failed"}, headers=auth_headers(superadmin["token"])
    )
    assert failed_logs.json() == []


async def test_trigger_starts_scenario_without_classifier(
    client: AsyncClient,
    superadmin: dict,
    session_factory: async_sessionmaker[AsyncSession],
    chat,
) -> None:
    workspace, assistant, headers = await setup_api(client, superadmin)
    await add_scenario(
        session_factory,
        workspace=workspace,
        assistant=assistant,
        graph=greeting_graph(),
        triggers=["заказ"],
    )

    response = await client.post(
        "/api/v1/public/assistant/query",
        json=query_payload(assistant["id"], "Как оформить заказ?"),
        headers=headers,
    )
    assert response.status_code == 200, response.text
    assert response.json()["text"] == "Здравствуйте! Чем помочь?"
    assert chat.messages == []
