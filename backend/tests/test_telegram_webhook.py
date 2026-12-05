"""Вебхук Telegram: секрет, идемпотентность, диалоги, эскалация и теги."""

from uuid import UUID

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import get_settings
from app.core.errors import LLMProviderError
from app.modules.assistants.models import Assistant
from app.modules.chat.models import Conversation, Message
from app.modules.engagement.models import BotUser
from app.shared.enums import MessageRole
from tests.conftest import (
    VALID_BOT_TOKEN,
    auth_headers,
    create_assistant,
    create_workspace,
)

SECRET_HEADER = "X-Telegram-Bot-Api-Secret-Token"
CHAT_ID = 555
ADMIN_A = 111
ADMIN_B = 222


@pytest.fixture(autouse=True)
def webhook_env(monkeypatch) -> None:
    monkeypatch.setenv("TELEGRAM_WEBHOOK_BASE_URL", "https://panel.test")
    monkeypatch.setenv("OPENCODE_GO_BASE_URL", "https://llm.test/v1")
    monkeypatch.setenv("OPENCODE_GO_API_KEY", "global-key")
    get_settings.cache_clear()
    yield


def make_update(
    update_id: int,
    *,
    text: str | None = "Сколько идёт доставка?",
    user_id: int = CHAT_ID,
    username: str = "client",
) -> dict:
    message = {
        "message_id": update_id,
        "from": {
            "id": user_id,
            "is_bot": False,
            "username": username,
            "first_name": "Иван",
            "language_code": "ru",
        },
        "chat": {"id": user_id, "type": "private"},
        "date": 1,
    }
    if text is not None:
        message["text"] = text
    return {"update_id": update_id, "message": message}


async def setup_assistant(
    client: AsyncClient,
    superadmin: dict,
    session_factory: async_sessionmaker[AsyncSession],
    *,
    admin_ids: list[int] | None = None,
) -> tuple[dict, dict, str]:
    workspace = await create_workspace(client, superadmin["token"], "Telegram")
    assistant = await create_assistant(
        client,
        superadmin["token"],
        workspace["id"],
        bot_token=VALID_BOT_TOKEN,
        admin_ids=admin_ids or [],
    )
    async with session_factory() as session:
        stored = await session.get(Assistant, UUID(assistant["id"]))
        assert stored is not None
        secret = stored.webhook_secret
    return workspace, assistant, secret


async def post_update(client: AsyncClient, assistant_id: str, secret: str, update: dict, **headers):
    return await client.post(
        f"/api/v1/telegram/webhook/{assistant_id}",
        json=update,
        headers={SECRET_HEADER: secret, **headers},
    )


async def test_webhook_requires_valid_secret(
    client: AsyncClient, superadmin: dict, session_factory
) -> None:
    _, assistant, _ = await setup_assistant(client, superadmin, session_factory)
    response = await client.post(
        f"/api/v1/telegram/webhook/{assistant['id']}",
        json=make_update(1),
        headers={SECRET_HEADER: "wrong-secret"},
    )
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "forbidden"


async def test_unknown_assistant_is_404(client: AsyncClient) -> None:
    from uuid import uuid4

    response = await client.post(
        f"/api/v1/telegram/webhook/{uuid4()}",
        json=make_update(1),
        headers={SECRET_HEADER: "whatever"},
    )
    assert response.status_code == 404


async def test_inactive_assistant_is_ignored(
    client: AsyncClient, superadmin: dict, session_factory, telegram
) -> None:
    workspace = await create_workspace(client, superadmin["token"], "Выключенный")
    assistant = await create_assistant(client, superadmin["token"], workspace["id"], name="Спит")
    async with session_factory() as session:
        stored = await session.get(Assistant, UUID(assistant["id"]))
        secret = stored.webhook_secret
    calls_before = len(telegram.calls)
    response = await post_update(client, assistant["id"], secret, make_update(1))
    assert response.status_code == 200
    assert len(telegram.calls) == calls_before


async def test_text_message_gets_answer_and_history(
    client: AsyncClient,
    superadmin: dict,
    session_factory,
    telegram,
    chat,
) -> None:
    _, assistant, secret = await setup_assistant(client, superadmin, session_factory)
    chat.answer = "Доставка занимает 2–5 дней."
    response = await post_update(client, assistant["id"], secret, make_update(1))
    assert response.status_code == 200
    assert response.json() == {"ok": True}

    assert telegram.messages_to(CHAT_ID) == ["Доставка занимает 2–5 дней."]
    assert "sendChatAction" in telegram.methods

    async with session_factory() as session:
        bot_user = await session.scalar(
            select(BotUser).where(BotUser.assistant_id == UUID(assistant["id"]))
        )
        conversation = await session.scalar(
            select(Conversation).where(Conversation.bot_user_id == bot_user.id)
        )
        messages = list(
            (
                await session.scalars(
                    select(Message)
                    .where(Message.conversation_id == conversation.id)
                    .order_by(Message.created_at.asc())
                )
            ).all()
        )
    assert bot_user.telegram_user_id == CHAT_ID
    assert bot_user.messages_count == 1
    assert [message.role for message in messages] == [
        MessageRole.USER,
        MessageRole.ASSISTANT,
    ]
    assert messages[0].content == "Сколько идёт доставка?"
    assert messages[1].content == "Доставка занимает 2–5 дней."


async def test_duplicate_update_is_ignored(
    client: AsyncClient, superadmin: dict, session_factory, telegram, chat
) -> None:
    _, assistant, secret = await setup_assistant(client, superadmin, session_factory)
    update = make_update(7)
    first = await post_update(client, assistant["id"], secret, update)
    second = await post_update(client, assistant["id"], secret, update)
    assert first.status_code == second.status_code == 200
    assert len(telegram.messages_to(CHAT_ID)) == 1


async def test_non_text_and_start(
    client: AsyncClient, superadmin: dict, session_factory, telegram, chat
) -> None:
    _, assistant, secret = await setup_assistant(client, superadmin, session_factory)

    sticker = make_update(2, text=None)
    await post_update(client, assistant["id"], secret, sticker)
    assert "понимаю только текст" in telegram.messages_to(CHAT_ID)[-1]

    await post_update(client, assistant["id"], secret, make_update(3, text="/start"))
    assert assistant["name"] in telegram.messages_to(CHAT_ID)[-1]


async def test_bot_blocked_marks_user(
    client: AsyncClient, superadmin: dict, session_factory, telegram, chat
) -> None:
    _, assistant, secret = await setup_assistant(client, superadmin, session_factory)
    telegram.blocked_chat_ids = {CHAT_ID}
    response = await post_update(client, assistant["id"], secret, make_update(1))
    assert response.status_code == 200
    async with session_factory() as session:
        bot_user = await session.scalar(
            select(BotUser).where(BotUser.assistant_id == UUID(assistant["id"]))
        )
    assert bot_user.is_blocked is True


async def test_my_chat_member_kicked_marks_blocked(
    client: AsyncClient, superadmin: dict, session_factory, chat
) -> None:
    _, assistant, secret = await setup_assistant(client, superadmin, session_factory)
    await post_update(client, assistant["id"], secret, make_update(1))
    kicked = {
        "update_id": 2,
        "my_chat_member": {
            "from": {"id": CHAT_ID, "is_bot": False, "first_name": "Иван"},
            "chat": {"id": CHAT_ID, "type": "private"},
            "new_chat_member": {"status": "kicked"},
        },
    }
    await post_update(client, assistant["id"], secret, kicked)
    async with session_factory() as session:
        bot_user = await session.scalar(
            select(BotUser).where(BotUser.assistant_id == UUID(assistant["id"]))
        )
    assert bot_user.is_blocked is True


async def test_human_request_escalates_once(
    client: AsyncClient,
    superadmin: dict,
    session_factory,
    telegram,
    chat,
) -> None:
    _, assistant, secret = await setup_assistant(
        client, superadmin, session_factory, admin_ids=[ADMIN_A, ADMIN_B]
    )
    await post_update(
        client, assistant["id"], secret, make_update(1, text="Позовите живого человека")
    )
    assert telegram.messages_to(CHAT_ID)[-1].startswith("Передал")
    assert "Требуется внимание" in telegram.messages_to(ADMIN_A)[-1]
    assert "Требуется внимание" in telegram.messages_to(ADMIN_B)[-1]
    assert chat.messages == []  # LLM не вызывался

    admin_count = len(telegram.messages_to(ADMIN_A))
    await post_update(client, assistant["id"], secret, make_update(2, text="Оператор, пожалуйста"))
    assert len(telegram.messages_to(ADMIN_A)) == admin_count


async def test_escalation_delivers_to_other_admins(
    client: AsyncClient, superadmin: dict, session_factory, telegram
) -> None:
    _, assistant, secret = await setup_assistant(
        client, superadmin, session_factory, admin_ids=[ADMIN_A, ADMIN_B]
    )
    telegram.blocked_chat_ids = {ADMIN_A}
    await post_update(client, assistant["id"], secret, make_update(1, text="Хочу живого человека"))
    assert ADMIN_A in [chat_id for chat_id, _ in telegram.failed_sends]
    assert "Требуется внимание" in telegram.messages_to(ADMIN_B)[-1]


async def test_pipeline_error_neutral_answer_and_escalation(
    client: AsyncClient, superadmin: dict, session_factory, telegram, chat
) -> None:
    _, assistant, secret = await setup_assistant(
        client, superadmin, session_factory, admin_ids=[ADMIN_A]
    )
    chat.error = LLMProviderError("provider down")
    await post_update(client, assistant["id"], secret, make_update(1))
    assert telegram.messages_to(CHAT_ID)[-1].startswith("Извините")
    admin_message = telegram.messages_to(ADMIN_A)[-1]
    assert "техническая ошибка" in admin_message


async def test_no_llm_key_escalates(
    client: AsyncClient,
    superadmin: dict,
    session_factory,
    telegram,
    monkeypatch,
) -> None:
    _, assistant, secret = await setup_assistant(
        client, superadmin, session_factory, admin_ids=[ADMIN_A]
    )
    monkeypatch.delenv("OPENCODE_GO_API_KEY", raising=False)
    monkeypatch.delenv("OPENCODE_GO_BASE_URL", raising=False)
    get_settings.cache_clear()
    await post_update(client, assistant["id"], secret, make_update(1))
    assert "временно не могу ответить" in telegram.messages_to(CHAT_ID)[-1]
    assert "LLM не настроен" in telegram.messages_to(ADMIN_A)[-1]


async def test_tagging_after_fifth_message_keeps_manual_tags(
    client: AsyncClient,
    superadmin: dict,
    session_factory,
    job_queue,
    tagging_chat,
) -> None:
    _, assistant, secret = await setup_assistant(client, superadmin, session_factory)
    await post_update(client, assistant["id"], secret, make_update(1))

    async with session_factory() as session:
        bot_user = await session.scalar(
            select(BotUser).where(BotUser.assistant_id == UUID(assistant["id"]))
        )
        bot_user_id = bot_user.id

    patched = await client.patch(
        f"/api/v1/workspaces/{assistant['workspace_id']}/assistants/{assistant['id']}"
        f"/users/{bot_user_id}",
        json={"tags_manual": ["VIP"]},
        headers=auth_headers(superadmin["token"]),
    )
    assert patched.status_code == 200, patched.text

    for update_id in range(2, 6):
        await post_update(
            client, assistant["id"], secret, make_update(update_id, text="Ещё вопрос")
        )

    assert len(job_queue.jobs("tag_bot_user")) == 1
    async with session_factory() as session:
        bot_user = await session.get(BotUser, bot_user_id)
    assert bot_user.tags == ["доставка", "vip"]
    assert bot_user.tags_manual == ["vip"]
    assert tagging_chat.messages
