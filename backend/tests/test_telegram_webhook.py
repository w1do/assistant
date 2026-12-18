"""Вебхук Telegram: секрет, идемпотентность, диалоги, эскалация, теги и диагностика."""

import logging
from pathlib import Path
from uuid import UUID

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import get_settings
from app.core.errors import LLMProviderError
from app.core.modules.manifest import ModuleManifest
from app.core.modules.registry import ModuleRegistry, module_store
from app.core.queue import get_job_queue
from app.modules.assistants.models import Assistant
from app.modules.chat.booking_guard import HONEST_RETRY_REPLY
from app.modules.chat.models import Conversation, Message
from app.modules.chat.prompts import (
    HUMAN_TRANSFER_REPEAT_REPLY,
    HUMAN_TRANSFER_REPLY,
    HUMAN_TRANSFER_UNAVAILABLE,
)
from app.modules.engagement.models import BotUser
from app.shared.enums import MessageRole
from app.shared.llm.base import ToolCall
from tests.conftest import (
    VALID_BOT_TOKEN,
    auth_headers,
    create_assistant,
    create_workspace,
)
from tests.modules_support import (  # noqa: F401 - фикстуры импортируются в тест
    assistant_module_row,
    install_module_row,
    modules_env_fixture,
)

SECRET_HEADER = "X-Telegram-Bot-Api-Secret-Token"
CHAT_ID = 555
ADMIN_A = 111
ADMIN_B = 222
API_PROXY_URL = "https://agents-flow-telegram.wotdenike.workers.dev"

# Модуль «упавшего инструмента»: сбой обработчика, как при недоступном сервисе.
FLAKY_MODULE_KEY = "flaky"
FLAKY_TOOL_NAME = "flaky_booking_hold"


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


class _RejectingQueue:
    """Очередь, которая не принимает задачи: имитация недоступного Redis."""

    async def enqueue(self, job, *args, **kwargs) -> bool:
        return False


def send_message_payloads(telegram, chat_id: int) -> list[dict]:
    """Payload-ы успешных sendMessage в указанный чат."""
    return [
        payload
        for method, payload in telegram.calls
        if method == "sendMessage" and payload.get("chat_id") == chat_id
    ]


async def flaky_hold(context, arguments: dict) -> dict:
    """Инструмент модуля падает на каждом вызове: обработчик не доходит до данных."""
    del context, arguments
    raise RuntimeError("сервис записи недоступен")


def register_flaky_module() -> None:
    """Модуль с падающим инструментом: пакет на диске для этого теста не нужен."""
    manifest = ModuleManifest(
        key=FLAKY_MODULE_KEY, name="Сбойный модуль", version="1.0.0", backend="module.py"
    )
    registry = ModuleRegistry(manifest, Path("."))
    registry.register_llm_tool(
        {
            "type": "function",
            "function": {
                "name": FLAKY_TOOL_NAME,
                "description": "Удерживает слот записи.",
                "parameters": {"type": "object", "properties": {}},
            },
        },
        flaky_hold,
    )
    module_store.add(registry.to_module())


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


async def test_assistant_answer_is_sent_as_html(
    client: AsyncClient, superadmin: dict, session_factory, telegram, chat
) -> None:
    """Ответ LLM уходит размеченным HTML, а в истории остаётся исходный markdown."""
    _, assistant, secret = await setup_assistant(client, superadmin, session_factory)
    chat.answer = "**Доставка** за 2 дня\n\n- курьер\n- пункт выдачи"
    await post_update(client, assistant["id"], secret, make_update(1))

    [payload] = send_message_payloads(telegram, CHAT_ID)
    assert payload["parse_mode"] == "HTML"
    assert "<b>Доставка</b>" in payload["text"]
    assert "• курьер" in payload["text"]
    assert "**" not in payload["text"]

    async with session_factory() as session:
        stored = (
            await session.scalars(
                select(Message)
                .where(Message.role == MessageRole.ASSISTANT)
                .order_by(Message.created_at.asc())
            )
        ).all()
    assert stored[-1].content == chat.answer


async def test_escalation_notification_is_sent_as_html(
    client: AsyncClient, superadmin: dict, session_factory, telegram
) -> None:
    """Уведомление администратору уходит с parse_mode HTML и без сырых маркеров."""
    _, assistant, secret = await setup_assistant(
        client, superadmin, session_factory, admin_ids=[ADMIN_A]
    )
    await post_update(
        client, assistant["id"], secret, make_update(1, text="**Срочно** позовите оператора")
    )

    [payload] = send_message_payloads(telegram, ADMIN_A)
    assert payload["parse_mode"] == "HTML"
    assert "Требуется внимание" in payload["text"]
    assert "<b>Срочно</b>" in payload["text"]
    assert "**" not in payload["text"]


async def test_html_parse_error_falls_back_to_plain_text(
    client: AsyncClient, superadmin: dict, session_factory, telegram, chat
) -> None:
    """400 can't parse entities: часть повторяется без parse_mode, отправка не падает."""
    _, assistant, secret = await setup_assistant(client, superadmin, session_factory)
    chat.answer = "**Доставка** за 2 дня"
    telegram.html_rejecting_chat_ids = {CHAT_ID}
    response = await post_update(client, assistant["id"], secret, make_update(1))

    assert response.status_code == 200
    assert telegram.messages_to(CHAT_ID) == ["Доставка за 2 дня"]


async def test_duplicate_update_is_ignored(
    client: AsyncClient, superadmin: dict, session_factory, telegram, chat, job_queue
) -> None:
    _, assistant, secret = await setup_assistant(client, superadmin, session_factory)
    update = make_update(7)
    first = await post_update(client, assistant["id"], secret, update)
    second = await post_update(client, assistant["id"], secret, update)
    assert first.status_code == second.status_code == 200
    assert len(telegram.messages_to(CHAT_ID)) == 1
    assert len(job_queue.jobs("handle_update")) == 1


async def test_enqueue_failure_returns_503_and_retry_processes_update(
    client: AsyncClient,
    superadmin: dict,
    session_factory,
    telegram,
    chat,
    app,
    job_queue,
) -> None:
    """Очередь недоступна: 503, апдейт не помечен обработанным, повтор проходит."""
    _, assistant, secret = await setup_assistant(client, superadmin, session_factory)
    update = make_update(11)
    app.dependency_overrides[get_job_queue] = lambda: _RejectingQueue()

    failed = await post_update(client, assistant["id"], secret, update)
    assert failed.status_code == 503
    assert failed.json()["error"]["code"] == "queue_unavailable"
    assert telegram.messages_to(CHAT_ID) == []
    assert job_queue.jobs("handle_update") == []

    app.dependency_overrides[get_job_queue] = lambda: job_queue
    retried = await post_update(client, assistant["id"], secret, update)
    assert retried.status_code == 200
    assert len(telegram.messages_to(CHAT_ID)) == 1
    assert len(job_queue.jobs("handle_update")) == 1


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


async def test_escalation_without_admins_tells_about_unavailable_admin(
    client: AsyncClient, superadmin: dict, session_factory, telegram, caplog
) -> None:
    """admin_ids пуст: уведомлять некого, поэтому нельзя обещать передачу администратору."""
    _, assistant, secret = await setup_assistant(client, superadmin, session_factory)
    with caplog.at_level(logging.WARNING, logger="app.modules.chat.escalation"):
        await post_update(
            client, assistant["id"], secret, make_update(1, text="Позовите живого человека")
        )
    answer = telegram.messages_to(CHAT_ID)[-1]
    assert answer == HUMAN_TRANSFER_UNAVAILABLE
    assert not answer.startswith("Передал")
    assert any("admin_ids" in record.message for record in caplog.records)


async def test_escalation_all_admins_failed_tells_about_unavailable_admin(
    client: AsyncClient, superadmin: dict, session_factory, telegram, caplog
) -> None:
    """Все отправки администраторам упали: пользователю другой текст и warning в лог."""
    _, assistant, secret = await setup_assistant(
        client, superadmin, session_factory, admin_ids=[ADMIN_A]
    )
    telegram.blocked_chat_ids = {ADMIN_A}
    with caplog.at_level(logging.WARNING, logger="app.modules.chat.escalation"):
        await post_update(
            client, assistant["id"], secret, make_update(1, text="Хочу живого человека")
        )
    assert telegram.messages_to(CHAT_ID)[-1] == HUMAN_TRANSFER_UNAVAILABLE
    assert any("не получил уведомление" in record.message for record in caplog.records)


async def test_escalation_cooldown_is_logged_and_answer_stays_honest(
    client: AsyncClient, superadmin: dict, session_factory, telegram, caplog
) -> None:
    """Повтор в пределах кулдауна: администратор уже уведомлён, это видно в логе."""
    _, assistant, secret = await setup_assistant(
        client, superadmin, session_factory, admin_ids=[ADMIN_A]
    )
    with caplog.at_level(logging.INFO, logger="app.modules.chat.escalation"):
        await post_update(
            client, assistant["id"], secret, make_update(1, text="Позовите живого человека")
        )
        await post_update(
            client, assistant["id"], secret, make_update(2, text="Оператор, пожалуйста")
        )
    assert telegram.messages_to(CHAT_ID)[0] == HUMAN_TRANSFER_REPLY
    assert telegram.messages_to(CHAT_ID)[1] == HUMAN_TRANSFER_REPEAT_REPLY
    assert len(telegram.messages_to(ADMIN_A)) == 1
    assert any("кулдаун" in record.message for record in caplog.records)


async def test_tool_failures_escalate_with_honest_card(
    client: AsyncClient,
    superadmin: dict,
    session_factory,
    telegram,
    chat,
    modules_env: Path,
) -> None:
    """Два сбоя инструмента подряд: карточка администратору, клиенту — честный текст."""
    register_flaky_module()
    workspace, assistant, secret = await setup_assistant(
        client, superadmin, session_factory, admin_ids=[ADMIN_A]
    )
    await install_module_row(session_factory, workspace["id"], key=FLAKY_MODULE_KEY)
    await assistant_module_row(session_factory, assistant["id"], key=FLAKY_MODULE_KEY, enabled=True)
    chat.answers = [
        "",
        "",
        "Окно подержим за вами, передам заявку Дарье — она подтвердит окно.",
    ]
    chat.tool_call_queue = [
        [ToolCall(name=FLAKY_TOOL_NAME, arguments={}, id="call_1")],
        [ToolCall(name=FLAKY_TOOL_NAME, arguments={}, id="call_2")],
    ]

    await post_update(
        client, assistant["id"], secret, make_update(1, text="Хочу ботокс в пятницу в 10:00")
    )

    # Клиент не получает ни обещания окна, ни перекладывания записи на человека.
    answer = telegram.messages_to(CHAT_ID)[-1]
    assert answer == HONEST_RETRY_REPLY
    for fragment in ("дарье", "подержим", "подтвердит", "передал"):
        assert fragment not in answer.lower()
    # Карточка администратору честная: факт сбоя и вопрос клиента, без обещаний.
    [card] = send_message_payloads(telegram, ADMIN_A)
    assert "Требуется внимание" in card["text"]
    assert "инструмент модуля отказал дважды подряд" in card["text"]
    assert "Хочу ботокс в пятницу в 10:00" in card["text"]

    # Повтор в пределах кулдауна: второй карточки нет, но и «вопрос передан» клиенту
    # не подставляется — фраза про сбой остаётся честной.
    chat.answers = ["", "", "Окно подержим за вами."]
    chat.tool_call_queue = [
        [ToolCall(name=FLAKY_TOOL_NAME, arguments={}, id="call_3")],
        [ToolCall(name=FLAKY_TOOL_NAME, arguments={}, id="call_4")],
    ]
    await post_update(
        client, assistant["id"], secret, make_update(2, text="Хочу ботокс в пятницу в 10:00")
    )

    assert telegram.messages_to(CHAT_ID)[-1] == HONEST_RETRY_REPLY
    assert len(send_message_payloads(telegram, ADMIN_A)) == 1


async def test_pipeline_error_without_admin_delivery_changes_answer(
    client: AsyncClient, superadmin: dict, session_factory, telegram, chat, caplog
) -> None:
    """Ошибка пайплайна без доставки уведомления: не утверждаем, что вопрос передан."""
    _, assistant, secret = await setup_assistant(
        client, superadmin, session_factory, admin_ids=[ADMIN_A]
    )
    telegram.blocked_chat_ids = {ADMIN_A}
    chat.error = LLMProviderError("provider down")
    with caplog.at_level(logging.WARNING, logger="app.modules.telegram.handler"):
        await post_update(client, assistant["id"], secret, make_update(1))
    answer = telegram.messages_to(CHAT_ID)[-1]
    assert answer.startswith("Извините")
    assert "передал" not in answer.lower()
    assert any("не получил уведомление" in record.message for record in caplog.records)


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


async def test_webhook_on_api_proxy_host_is_error(
    client: AsyncClient, superadmin: dict, telegram, monkeypatch
) -> None:
    """Webhook на хосте прокси Bot API: ошибка в карточке, setWebhook не вызывается."""
    monkeypatch.setenv("TELEGRAM_API_BASE_URL", API_PROXY_URL)
    monkeypatch.setenv("TELEGRAM_WEBHOOK_BASE_URL", API_PROXY_URL)
    get_settings.cache_clear()
    workspace = await create_workspace(client, superadmin["token"], "Прокси")
    assistant = await create_assistant(
        client, superadmin["token"], workspace["id"], name="Прокси", bot_token=VALID_BOT_TOKEN
    )
    assert assistant["webhook_status"] == "error"
    assert "прокси Bot API" in assistant["webhook_error"]
    assert assistant["is_active"] is False
    assert "setWebhook" not in telegram.methods


async def test_activation_reports_actual_webhook_url(
    client: AsyncClient, superadmin: dict, telegram
) -> None:
    """Расхождение url из getWebhookInfo: ошибка с фактическим адресом в тексте."""
    workspace = await create_workspace(client, superadmin["token"], "Расхождение")
    assistant = await create_assistant(
        client, superadmin["token"], workspace["id"], name="Активация"
    )
    base = f"/api/v1/workspaces/{workspace['id']}/assistants/{assistant['id']}"
    patched = await client.patch(
        base, json={"bot_token": VALID_BOT_TOKEN}, headers=auth_headers(superadmin["token"])
    )
    assert patched.status_code == 200, patched.text
    telegram.webhook_info_url = f"{API_PROXY_URL}/api/v1/telegram/webhook/{assistant['id']}"

    activated = await client.post(f"{base}/activate", headers=auth_headers(superadmin["token"]))
    assert activated.status_code == 200, activated.text
    assert activated.json()["webhook_status"] == "error"
    assert telegram.webhook_info_url in activated.json()["webhook_error"]
    assert activated.json()["is_active"] is False


async def test_activation_ok_when_telegram_confirms_url(
    client: AsyncClient, superadmin: dict, telegram
) -> None:
    """Совпадение url из getWebhookInfo с ожидаемым: активация успешна."""
    workspace = await create_workspace(client, superadmin["token"], "Подтверждение")
    assistant = await create_assistant(
        client, superadmin["token"], workspace["id"], name="Активация"
    )
    base = f"/api/v1/workspaces/{workspace['id']}/assistants/{assistant['id']}"
    patched = await client.patch(
        base, json={"bot_token": VALID_BOT_TOKEN}, headers=auth_headers(superadmin["token"])
    )
    assert patched.status_code == 200, patched.text

    activated = await client.post(f"{base}/activate", headers=auth_headers(superadmin["token"]))
    assert activated.status_code == 200, activated.text
    assert activated.json()["webhook_status"] == "ok"
    assert activated.json()["webhook_error"] is None
    assert activated.json()["is_active"] is True
    assert telegram.webhook_url == f"https://panel.test/api/v1/telegram/webhook/{assistant['id']}"
    assert "getWebhookInfo" in telegram.methods


async def test_test_telegram_returns_webhook_diagnostics(
    client: AsyncClient, superadmin: dict, telegram
) -> None:
    """Проверка в Telegram отдаёт адрес вебхука, очередь апдейтов и ошибку доставки."""
    workspace = await create_workspace(client, superadmin["token"], "Диагностика")
    assistant = await create_assistant(
        client,
        superadmin["token"],
        workspace["id"],
        name="Диагностика",
        bot_token=VALID_BOT_TOKEN,
        admin_ids=[CHAT_ID],
    )
    telegram.pending_update_count = 2
    telegram.last_error_message = "Wrong response from the webhook: 404 Not Found"

    response = await client.post(
        f"/api/v1/workspaces/{workspace['id']}/assistants/{assistant['id']}/test-telegram",
        headers=auth_headers(superadmin["token"]),
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["ok"] is True
    assert body["webhook_url"] == f"https://panel.test/api/v1/telegram/webhook/{assistant['id']}"
    assert body["pending_update_count"] == 2
    assert body["last_error_message"] == "Wrong response from the webhook: 404 Not Found"
    assert body["webhook_status"] == "ok"


async def test_test_telegram_survives_missing_webhook_info(
    client: AsyncClient, superadmin: dict, telegram
) -> None:
    """getWebhookInfo недоступен через прокси: тест доставки всё равно отвечает 200."""
    workspace = await create_workspace(client, superadmin["token"], "Без getWebhookInfo")
    assistant = await create_assistant(
        client,
        superadmin["token"],
        workspace["id"],
        name="Без getWebhookInfo",
        bot_token=VALID_BOT_TOKEN,
        admin_ids=[CHAT_ID],
    )
    telegram.webhook_info_fails = True

    response = await client.post(
        f"/api/v1/workspaces/{workspace['id']}/assistants/{assistant['id']}/test-telegram",
        headers=auth_headers(superadmin["token"]),
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["ok"] is True
    assert body["delivered_to"] == [CHAT_ID]
    assert body["webhook_url"] is None
    assert body["pending_update_count"] == 0
    assert body["last_error_message"] is None
    assert body["webhook_status"] == assistant["webhook_status"]
