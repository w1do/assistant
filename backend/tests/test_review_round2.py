"""Ревью #2: гонка баланса в callback, сбой списания и TTL только для API-задач."""

from datetime import timedelta
from uuid import UUID, uuid4

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import get_settings
from app.modules.assistants.models import Assistant
from app.modules.billing import service
from app.modules.billing.models import BalanceTransaction
from app.modules.chat.models import RequestLog
from app.modules.chat.prompts import NEUTRAL_NO_BALANCE
from app.modules.public_api.models import ApiKey
from app.modules.scenarios.models import Scenario, ScenarioActivation, ScenarioVersion
from app.modules.users.models import User
from app.modules.workspaces.models import Workspace
from app.shared.enums import (
    BalanceTransactionKind,
    Channel,
    RequestStatus,
    ScenarioStatus,
)
from app.shared.time import utcnow
from app.workers import tasks
from tests.conftest import (
    VALID_BOT_TOKEN,
    auth_headers,
    create_api_key,
    create_assistant,
    create_workspace,
    top_up_balance,
)

SECRET_HEADER = "X-Telegram-Bot-Api-Secret-Token"
CHAT_ID = 777
ADMIN_ID = 333


@pytest.fixture(autouse=True)
def review_round2_env(monkeypatch) -> None:
    monkeypatch.setenv("TELEGRAM_WEBHOOK_BASE_URL", "https://panel.test")
    monkeypatch.setenv("OPENCODE_GO_BASE_URL", "https://llm.test/v1")
    monkeypatch.setenv("OPENCODE_GO_API_KEY", "global-key")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def make_update(update_id: int, text: str) -> dict:
    return {
        "update_id": update_id,
        "message": {
            "message_id": update_id,
            "from": {"id": CHAT_ID, "is_bot": False, "username": "client"},
            "chat": {"id": CHAT_ID, "type": "private"},
            "date": 1,
            "text": text,
        },
    }


def make_callback(update_id: int, data: str) -> dict:
    return {
        "update_id": update_id,
        "callback_query": {
            "id": f"callback-{update_id}",
            "from": {"id": CHAT_ID, "is_bot": False, "username": "client"},
            "message": {"chat": {"id": CHAT_ID, "type": "private"}},
            "data": data,
        },
    }


def greeting_graph() -> dict:
    return {
        "nodes": [
            {
                "id": "start",
                "type": "message",
                "text": "Здравствуйте! Чем помочь?",
                "buttons": [{"id": "price", "label": "Цена"}],
                "action": {"kind": "none"},
                "position": {"x": 0, "y": 0},
            },
            {
                "id": "price",
                "type": "message",
                "text": "Оставьте контакт, и мы перезвоним.",
                "buttons": [],
                "action": {"kind": "none"},
                "position": {"x": 0, "y": 0},
            },
        ],
        "edges": [
            {
                "id": "e-price",
                "source": "start",
                "target": "price",
                "mode": "await_input",
                "condition": {"button_id": "price"},
            }
        ],
        "meta": {"schema_version": "1", "start_node_id": "start"},
    }


async def add_scenario(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    workspace: dict,
    assistant: dict,
) -> None:
    """Опубликованный сценарий с триггером: текст ведёт в сценарий без классификатора."""
    async with session_factory() as session:
        scenario = Scenario(
            workspace_id=UUID(workspace["id"]),
            name="Приветствие",
            status=ScenarioStatus.PUBLISHED,
            current_version=1,
            triggers=["привет"],
        )
        session.add(scenario)
        await session.flush()
        session.add(
            ScenarioVersion(
                scenario_id=scenario.id,
                workspace_id=UUID(workspace["id"]),
                version_number=1,
                graph=greeting_graph(),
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


async def post_update(client: AsyncClient, assistant_id: str, secret: str, update: dict):
    return await client.post(
        f"/api/v1/telegram/webhook/{assistant_id}",
        json=update,
        headers={SECRET_HEADER: secret},
    )


async def test_callback_balance_race_closes_log_and_refuses(
    client: AsyncClient,
    superadmin: dict,
    session_factory: async_sessionmaker[AsyncSession],
    telegram,
    billing_enforced,
    monkeypatch,
) -> None:
    """Гонка баланса на кнопке: журнал failed, отказ пользователю и без исключения из callback."""
    workspace = await create_workspace(client, superadmin["token"], "Гонка callback")
    assistant = await create_assistant(
        client,
        superadmin["token"],
        workspace["id"],
        bot_token=VALID_BOT_TOKEN,
        admin_ids=[ADMIN_ID],
    )
    async with session_factory() as session:
        stored = await session.get(Assistant, UUID(assistant["id"]))
        assert stored is not None
        secret = stored.webhook_secret
    await add_scenario(session_factory, workspace=workspace, assistant=assistant)
    await top_up_balance(client, superadmin["token"], workspace["id"], amount_minor=1000)

    first = await post_update(client, assistant["id"], secret, make_update(1, "Привет"))
    assert first.status_code == 200, first.text

    # В базе баланс 0, но проверка видит прочитанные раньше 100 копеек: списание упадёт.
    async with session_factory() as session:
        stored_workspace = await session.get(Workspace, UUID(workspace["id"]))
        assert stored_workspace is not None
        stored_workspace.balance_minor = 0
        await session.commit()
    monkeypatch.setattr(service, "balance_minor", lambda workspace: 100)

    response = await post_update(client, assistant["id"], secret, make_callback(2, "scn:price"))

    assert response.status_code == 200, response.text
    assert telegram.messages_to(CHAT_ID)[-1] == NEUTRAL_NO_BALANCE
    async with session_factory() as session:
        log = await session.scalar(select(RequestLog).where(RequestLog.question == "кнопка price"))
        charges = list(
            (
                await session.scalars(
                    select(BalanceTransaction).where(
                        BalanceTransaction.kind == BalanceTransactionKind.CHARGE
                    )
                )
            ).all()
        )
        stored_workspace = await session.get(Workspace, UUID(workspace["id"]))
    assert log is not None
    assert (log.status, log.error_code) == (RequestStatus.FAILED, "insufficient_funds")
    assert log.charged_minor == 0
    # Оплачен только приветственный ответ: повторного списания за кнопку нет.
    assert len(charges) == 1
    assert stored_workspace is not None and stored_workspace.balance_minor == 0


async def test_charge_error_closes_log_and_returns_500(
    app,
    client: AsyncClient,
    superadmin: dict,
    session_factory: async_sessionmaker[AsyncSession],
    billing_enforced,
    monkeypatch,
) -> None:
    """Иная ошибка списания закрывает журнал internal_error, текст исключения — только в логе."""
    workspace = await create_workspace(client, superadmin["token"], "Сбой списания")
    assistant = await create_assistant(client, superadmin["token"], workspace["id"])
    created = await create_api_key(client, superadmin["token"], workspace["id"], assistant["id"])
    await top_up_balance(client, superadmin["token"], workspace["id"], amount_minor=100)

    async def broken_charge(*args, **kwargs):
        raise RuntimeError("boom: SELECT * FROM users")

    monkeypatch.setattr(service, "charge_request", broken_charge)

    # Транспорт без проброса исключений: проверяем именно ответ 500 приложения.
    async with AsyncClient(
        transport=ASGITransport(app=app, raise_app_exceptions=False), base_url="http://test"
    ) as raw_client:
        response = await raw_client.post(
            "/api/v1/public/assistant/query",
            json={
                "assistant_id": assistant["id"],
                "message": "Сколько идёт доставка?",
                "external_user_id": "avito-user-1",
            },
            headers=auth_headers(created["key"]),
        )

    assert response.status_code == 500, response.text
    assert response.json()["error"]["code"] == "internal_error"
    async with session_factory() as session:
        log = await session.scalar(select(RequestLog))
    assert log is not None
    assert (log.status, log.error_code, log.error_message) == (
        RequestStatus.FAILED,
        "internal_error",
        "Внутренняя ошибка",
    )


async def test_stale_cron_closes_only_api_tasks(
    session_factory: async_sessionmaker[AsyncSession], worker_deps
) -> None:
    """TTL закрывает задачи публичного API, телеграм-журналы не трогает."""
    ttl = get_settings().api_task_ttl_minutes
    stale_at = utcnow() - timedelta(minutes=ttl + 1)
    async with session_factory() as session:
        user = User(
            email=f"stale-{uuid4()}@example.com",
            password_hash="hash",
            full_name="Владелец",
            is_email_confirmed=True,
            is_active=True,
        )
        session.add(user)
        await session.flush()
        workspace = Workspace(
            name="Аккаунт",
            slug=f"acct-{uuid4().hex[:12]}",
            owner_id=user.id,
        )
        session.add(workspace)
        await session.flush()
        assistant = Assistant(workspace_id=workspace.id, name="Ассистент", api_enabled=True)
        session.add(assistant)
        await session.flush()
        api_key = ApiKey(
            assistant_id=assistant.id,
            key_hash=f"hash-{uuid4().hex}",
            prefix="ast_",
            last4="0000",
        )
        session.add(api_key)
        await session.flush()
        api_log = RequestLog(
            workspace_id=workspace.id,
            assistant_id=assistant.id,
            api_key_id=api_key.id,
            channel=Channel.API,
            external_user_id="avito-user-1",
            question="Вопрос API",
            status=RequestStatus.PENDING,
            created_at=stale_at,
        )
        telegram_log = RequestLog(
            workspace_id=workspace.id,
            assistant_id=assistant.id,
            channel=Channel.TELEGRAM,
            external_user_id="123",
            question="Вопрос Telegram",
            status=RequestStatus.PENDING,
            created_at=stale_at,
        )
        session.add_all([api_log, telegram_log])
        await session.commit()
        api_log_id, telegram_log_id = api_log.id, telegram_log.id

    await tasks.fail_stale_api_tasks({"deps": worker_deps})

    async with session_factory() as session:
        api_stored = await session.get(RequestLog, api_log_id)
        telegram_stored = await session.get(RequestLog, telegram_log_id)
    assert api_stored is not None
    assert (api_stored.status, api_stored.error_code) == (RequestStatus.FAILED, "timeout")
    assert telegram_stored is not None
    assert (telegram_stored.status, telegram_stored.error_code) == (RequestStatus.PENDING, None)
