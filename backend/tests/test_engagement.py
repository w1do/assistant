"""Пользователи бота, теги, сообщения и рассылки."""

import subprocess
import sys
from datetime import timedelta
from pathlib import Path
from uuid import UUID

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.db import Base
from app.core.queue import get_job_queue
from app.modules.chat import repository as chat_repository
from app.modules.engagement.models import BotUser, Broadcast, BroadcastRecipient
from app.shared.enums import (
    BroadcastRecipientStatus,
    BroadcastStatus,
    Channel,
    MessageRole,
)
from app.shared.time import utcnow
from app.workers.tasks import recover_stale_broadcasts
from tests.conftest import (
    VALID_BOT_TOKEN,
    add_member,
    auth_headers,
    create_assistant,
    create_workspace,
    register_and_login,
)


@pytest.fixture(autouse=True)
def broadcast_env(monkeypatch) -> None:
    monkeypatch.setenv("TELEGRAM_WEBHOOK_BASE_URL", "https://panel.test")
    from app.core.config import get_settings

    get_settings.cache_clear()
    yield


async def setup(
    client: AsyncClient, superadmin: dict, *, with_token: bool = False
) -> tuple[dict, dict]:
    workspace = await create_workspace(client, superadmin["token"], "Вовлечение")
    assistant = await create_assistant(
        client,
        superadmin["token"],
        workspace["id"],
        name="Помощник",
        bot_token=VALID_BOT_TOKEN if with_token else None,
    )
    return workspace, assistant


async def add_bot_user(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    assistant_id: str,
    telegram_user_id: int,
    tags: list[str] | None = None,
    tags_manual: list[str] | None = None,
    is_blocked: bool = False,
    last_message_at=None,
) -> UUID:
    async with session_factory() as session:
        bot_user = BotUser(
            assistant_id=UUID(assistant_id),
            telegram_user_id=telegram_user_id,
            username=f"user{telegram_user_id}",
            first_name="Клиент",
            tags=tags or [],
            tags_manual=tags_manual or [],
            is_blocked=is_blocked,
            last_message_at=last_message_at,
        )
        session.add(bot_user)
        await session.commit()
        return bot_user.id


async def test_users_list_filters_tags_and_search(
    client: AsyncClient, superadmin: dict, session_factory
) -> None:
    workspace, assistant = await setup(client, superadmin)
    await add_bot_user(
        session_factory,
        assistant_id=assistant["id"],
        telegram_user_id=1001,
        tags=["vip"],
    )
    await add_bot_user(
        session_factory,
        assistant_id=assistant["id"],
        telegram_user_id=1002,
        tags=["оплата"],
    )
    await add_bot_user(
        session_factory,
        assistant_id=assistant["id"],
        telegram_user_id=1003,
        is_blocked=True,
    )
    base = f"/api/v1/workspaces/{workspace['id']}/assistants/{assistant['id']}/users"

    listing = await client.get(base, headers=auth_headers(superadmin["token"]))
    assert listing.status_code == 200, listing.text
    assert listing.json()["total"] == 3

    by_tag = await client.get(
        base, params={"tag": "vip"}, headers=auth_headers(superadmin["token"])
    )
    assert [item["telegram_user_id"] for item in by_tag.json()["items"]] == [1001]

    by_search = await client.get(
        base, params={"search": "user1002"}, headers=auth_headers(superadmin["token"])
    )
    assert [item["telegram_user_id"] for item in by_search.json()["items"]] == [1002]

    paginated = await client.get(
        base,
        params={"page": 1, "page_size": 1},
        headers=auth_headers(superadmin["token"]),
    )
    assert paginated.json()["total"] == 3
    assert len(paginated.json()["items"]) == 1

    second_page = await client.get(
        base,
        params={"page": 2, "page_size": 1},
        headers=auth_headers(superadmin["token"]),
    )
    assert second_page.json()["total"] == 3
    assert len(second_page.json()["items"]) == 1
    assert second_page.json()["items"] != paginated.json()["items"]

    too_big = await client.get(
        base,
        params={"page_size": 201},
        headers=auth_headers(superadmin["token"]),
    )
    assert too_big.status_code == 422


async def test_manual_tags_normalized_and_llm_tags_kept(
    client: AsyncClient, superadmin: dict, session_factory
) -> None:
    workspace, assistant = await setup(client, superadmin)
    bot_user_id = await add_bot_user(
        session_factory,
        assistant_id=assistant["id"],
        telegram_user_id=1001,
        tags=["vip"],
    )
    base = f"/api/v1/workspaces/{workspace['id']}/assistants/{assistant['id']}/users/{bot_user_id}"
    patched = await client.patch(
        base,
        json={"tags_manual": ["VIP", "  Оплата ", "vip"]},
        headers=auth_headers(superadmin["token"]),
    )
    assert patched.status_code == 200, patched.text
    body = patched.json()
    assert body["tags"] == ["vip"]
    assert body["tags_manual"] == ["vip", "оплата"]

    detail = await client.get(base, headers=auth_headers(superadmin["token"]))
    assert detail.json()["tags_manual"] == ["vip", "оплата"]

    tags = await client.get(
        f"/api/v1/workspaces/{workspace['id']}/assistants/{assistant['id']}/users/tags",
        headers=auth_headers(superadmin["token"]),
    )
    assert tags.status_code == 200
    counters = {item["tag"]: item["count"] for item in tags.json()}
    assert counters == {"vip": 1, "оплата": 1}

    tags_url = f"/api/v1/workspaces/{workspace['id']}/assistants/{assistant['id']}/users/tags"
    tags_first = await client.get(
        tags_url, params={"page": 1, "page_size": 1}, headers=auth_headers(superadmin["token"])
    )
    tags_second = await client.get(
        tags_url, params={"page": 2, "page_size": 1}, headers=auth_headers(superadmin["token"])
    )
    assert tags_first.status_code == 200, tags_first.text
    assert len(tags_first.json()) == 1
    assert len(tags_second.json()) == 1
    assert tags_first.json()[0]["tag"] != tags_second.json()[0]["tag"]

    tags_too_big = await client.get(
        tags_url, params={"page_size": 201}, headers=auth_headers(superadmin["token"])
    )
    assert tags_too_big.status_code == 422


async def test_broadcasts_list_pagination(
    client: AsyncClient, superadmin: dict, session_factory, telegram
) -> None:
    workspace, assistant = await setup(client, superadmin, with_token=True)
    await add_bot_user(session_factory, assistant_id=assistant["id"], telegram_user_id=3001)
    base = f"/api/v1/workspaces/{workspace['id']}/assistants/{assistant['id']}/broadcasts"
    created = await client.post(
        base, json={"text": "Привет"}, headers=auth_headers(superadmin["token"])
    )
    assert created.status_code == 201, created.text

    first = await client.get(
        base, params={"page": 1, "page_size": 1}, headers=auth_headers(superadmin["token"])
    )
    assert first.status_code == 200, first.text
    assert [item["id"] for item in first.json()] == [created.json()["id"]]

    second = await client.get(
        base, params={"page": 2, "page_size": 1}, headers=auth_headers(superadmin["token"])
    )
    assert second.json() == []

    too_big = await client.get(
        base, params={"page_size": 201}, headers=auth_headers(superadmin["token"])
    )
    assert too_big.status_code == 422


async def test_user_messages_endpoint(
    client: AsyncClient, superadmin: dict, session_factory
) -> None:
    workspace, assistant = await setup(client, superadmin)
    bot_user_id = await add_bot_user(
        session_factory, assistant_id=assistant["id"], telegram_user_id=1001
    )
    async with session_factory() as session:
        conversation = await chat_repository.get_or_create_conversation(
            session,
            assistant_id=UUID(assistant["id"]),
            channel=Channel.TELEGRAM,
            external_user_id="1001",
            bot_user_id=bot_user_id,
        )
        await chat_repository.create_message(
            session,
            conversation_id=conversation.id,
            role=MessageRole.USER,
            content="Есть ли скидки?",
            channel=Channel.TELEGRAM,
            external_user_id="1001",
        )
        await chat_repository.create_message(
            session,
            conversation_id=conversation.id,
            role=MessageRole.ASSISTANT,
            content="Да, есть.",
            channel=Channel.TELEGRAM,
            external_user_id="1001",
            is_fallback=True,
        )
        await session.commit()

    response = await client.get(
        f"/api/v1/workspaces/{workspace['id']}/assistants/{assistant['id']}"
        f"/users/{bot_user_id}/messages",
        headers=auth_headers(superadmin["token"]),
    )
    assert response.status_code == 200, response.text
    messages = response.json()
    assert [message["role"] for message in messages] == ["user", "assistant"]
    assert messages[1]["is_fallback"] is True


async def test_editor_cannot_manage_engagement(client: AsyncClient, superadmin: dict) -> None:
    editor = await register_and_login(client, email="engagement-editor@example.com")
    workspace, assistant = await setup(client, superadmin)
    await add_member(
        client,
        owner_token=superadmin["token"],
        workspace_id=workspace["id"],
        user=editor,
        role="editor",
    )
    response = await client.get(
        f"/api/v1/workspaces/{workspace['id']}/assistants/{assistant['id']}/users",
        headers=auth_headers(editor["token"]),
    )
    assert response.status_code == 403


async def test_broadcast_by_tag_with_blocked_and_rate_limit(
    client: AsyncClient,
    superadmin: dict,
    session_factory,
    telegram,
) -> None:
    workspace, assistant = await setup(client, superadmin, with_token=True)
    await add_bot_user(
        session_factory,
        assistant_id=assistant["id"],
        telegram_user_id=1001,
        tags=["vip"],
    )
    await add_bot_user(
        session_factory,
        assistant_id=assistant["id"],
        telegram_user_id=1002,
        tags=["vip"],
    )
    await add_bot_user(
        session_factory,
        assistant_id=assistant["id"],
        telegram_user_id=1003,
        tags=["vip"],
        is_blocked=True,
    )
    await add_bot_user(
        session_factory,
        assistant_id=assistant["id"],
        telegram_user_id=1004,
        tags=["другое"],
    )
    telegram.rate_limited_once = {1002}

    base = f"/api/v1/workspaces/{workspace['id']}/assistants/{assistant['id']}/broadcasts"
    response = await client.post(
        base,
        json={"tag": "vip", "text": "Привет! У нас новинки."},
        headers=auth_headers(superadmin["token"]),
    )
    assert response.status_code == 201, response.text
    broadcast = response.json()
    detail = await client.get(
        f"{base}/{broadcast['id']}", headers=auth_headers(superadmin["token"])
    )
    assert detail.json()["status"] == "done"
    assert detail.json()["total"] == 3
    assert detail.json()["sent"] == 2
    assert detail.json()["blocked"] == 1
    assert detail.json()["failed"] == 0
    assert len(telegram.messages_to(1001)) == 1
    assert len(telegram.messages_to(1002)) == 1  # после 429-ретрая
    assert telegram.messages_to(1004) == []

    repeated = await client.post(
        base,
        json={"tag": "vip", "text": "Ещё одна"},
        headers=auth_headers(superadmin["token"]),
    )
    assert repeated.status_code == 409
    assert repeated.json()["error"]["code"] == "broadcast_rate_limited"

    unknown_tag = await client.post(
        base,
        json={"tag": "нет-такого", "text": "Никому"},
        headers=auth_headers(superadmin["token"]),
    )
    assert unknown_tag.status_code == 400
    assert unknown_tag.json()["error"]["code"] == "bad_request"

    listing = await client.get(base, headers=auth_headers(superadmin["token"]))
    assert [item["id"] for item in listing.json()] == [broadcast["id"]]


async def test_broadcast_marks_blocked_on_403(
    client: AsyncClient, superadmin: dict, session_factory, telegram
) -> None:
    workspace, assistant = await setup(client, superadmin, with_token=True)
    bot_user_id = await add_bot_user(
        session_factory, assistant_id=assistant["id"], telegram_user_id=2001
    )
    telegram.blocked_chat_ids = {2001}
    response = await client.post(
        f"/api/v1/workspaces/{workspace['id']}/assistants/{assistant['id']}/broadcasts",
        json={"text": "Всем привет"},
        headers=auth_headers(superadmin["token"]),
    )
    assert response.status_code == 201, response.text
    detail = await client.get(
        f"/api/v1/workspaces/{workspace['id']}/assistants/{assistant['id']}"
        f"/broadcasts/{response.json()['id']}",
        headers=auth_headers(superadmin["token"]),
    )
    body = detail.json()
    assert body["status"] == "done"
    assert body["blocked"] == 1
    assert body["sent"] == 0
    async with session_factory() as session:
        bot_user = await session.get(BotUser, bot_user_id)
    assert bot_user.is_blocked is True


async def test_cancel_queued_broadcast(
    client: AsyncClient, superadmin: dict, session_factory
) -> None:
    workspace, assistant = await setup(client, superadmin)
    async with session_factory() as session:
        broadcast = Broadcast(
            assistant_id=UUID(assistant["id"]),
            text="Отменяемая",
            status=BroadcastStatus.QUEUED,
        )
        session.add(broadcast)
        await session.commit()
        broadcast_id = broadcast.id

    response = await client.post(
        f"/api/v1/workspaces/{workspace['id']}/assistants/{assistant['id']}"
        f"/broadcasts/{broadcast_id}/cancel",
        headers=auth_headers(superadmin["token"]),
    )
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "cancelled"

    repeated = await client.post(
        f"/api/v1/workspaces/{workspace['id']}/assistants/{assistant['id']}"
        f"/broadcasts/{broadcast_id}/cancel",
        headers=auth_headers(superadmin["token"]),
    )
    assert repeated.status_code == 409


async def test_broadcast_requires_admin(client: AsyncClient, superadmin: dict) -> None:
    editor = await register_and_login(client, email="broadcast-editor@example.com")
    workspace, assistant = await setup(client, superadmin, with_token=True)
    await add_member(
        client,
        owner_token=superadmin["token"],
        workspace_id=workspace["id"],
        user=editor,
        role="editor",
    )
    response = await client.post(
        f"/api/v1/workspaces/{workspace['id']}/assistants/{assistant['id']}/broadcasts",
        json={"text": "Нельзя"},
        headers=auth_headers(editor["token"]),
    )
    assert response.status_code == 403


async def test_tagging_skipped_without_global_key(
    client: AsyncClient,
    superadmin: dict,
    session_factory,
    worker_deps,
    tagging_chat,
    monkeypatch,
) -> None:
    from app.core.config import get_settings
    from app.workers.tasks import tag_bot_user

    _, assistant = await setup(client, superadmin)
    bot_user_id = await add_bot_user(
        session_factory, assistant_id=assistant["id"], telegram_user_id=1001
    )
    async with session_factory() as session:
        conversation = await chat_repository.get_or_create_conversation(
            session,
            assistant_id=UUID(assistant["id"]),
            channel=Channel.TELEGRAM,
            external_user_id="1001",
            bot_user_id=bot_user_id,
        )
        await chat_repository.create_message(
            session,
            conversation_id=conversation.id,
            role=MessageRole.USER,
            content="Хочу вернуть заказ",
            channel=Channel.TELEGRAM,
            external_user_id="1001",
        )
        await session.commit()

    monkeypatch.delenv("OPENCODE_GO_API_KEY", raising=False)
    get_settings.cache_clear()
    await tag_bot_user({"deps": worker_deps}, str(bot_user_id))

    assert tagging_chat.messages == []
    async with session_factory() as session:
        bot_user = await session.get(BotUser, bot_user_id)
    assert bot_user.tags == []


class _BrokenQueue:
    """Очередь, которая не принимает задачи: имитация упавшего Redis."""

    async def enqueue(self, job, *args, **kwargs) -> bool:
        raise RuntimeError("redis down")


class _AcceptingQueue:
    """Очередь, которая принимает задачу, но не выполняет её (как живой arq)."""

    def __init__(self) -> None:
        self.jobs: list[tuple] = []

    async def enqueue(self, job, *args, **kwargs) -> bool:
        self.jobs.append((job, args, kwargs))
        return True


async def add_broadcast_with_recipients(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    assistant_id: str,
    status: BroadcastStatus,
    text: str,
    recipients: list[tuple[int, BroadcastRecipientStatus]],
    created_at=None,
    started_at=None,
) -> UUID:
    async with session_factory() as session:
        broadcast = Broadcast(
            assistant_id=UUID(assistant_id),
            text=text,
            status=status,
            total=len(recipients),
            created_at=created_at or utcnow(),
            started_at=started_at,
        )
        session.add(broadcast)
        await session.flush()
        for telegram_user_id, recipient_status in recipients:
            bot_user = await session.scalar(
                select(BotUser).where(
                    BotUser.assistant_id == UUID(assistant_id),
                    BotUser.telegram_user_id == telegram_user_id,
                )
            )
            assert bot_user is not None
            session.add(
                BroadcastRecipient(
                    broadcast_id=broadcast.id,
                    bot_user_id=bot_user.id,
                    status=recipient_status,
                )
            )
        await session.commit()
        return broadcast.id


async def test_broadcast_marks_done_and_counts_recipients(
    client: AsyncClient, superadmin: dict, session_factory, telegram
) -> None:
    """Успешная рассылка: статус done, счётчики и статусы получателей обновились."""
    workspace, assistant = await setup(client, superadmin, with_token=True)
    await add_bot_user(session_factory, assistant_id=assistant["id"], telegram_user_id=1101)
    await add_bot_user(session_factory, assistant_id=assistant["id"], telegram_user_id=1102)
    response = await client.post(
        f"/api/v1/workspaces/{workspace['id']}/assistants/{assistant['id']}/broadcasts",
        json={"text": "Новая коллекция уже в продаже"},
        headers=auth_headers(superadmin["token"]),
    )
    assert response.status_code == 201, response.text
    created = response.json()
    detail = await client.get(
        f"/api/v1/workspaces/{workspace['id']}/assistants/{assistant['id']}"
        f"/broadcasts/{created['id']}",
        headers=auth_headers(superadmin["token"]),
    )
    body = detail.json()
    assert body["status"] == "done"
    assert (body["total"], body["sent"], body["failed"], body["blocked"]) == (2, 2, 0, 0)
    assert body["started_at"] is not None
    assert body["finished_at"] is not None
    assert telegram.messages_to(1101) == ["Новая коллекция уже в продаже"]
    assert telegram.messages_to(1102) == ["Новая коллекция уже в продаже"]

    async with session_factory() as session:
        recipients = list(
            (
                await session.scalars(
                    select(BroadcastRecipient).where(
                        BroadcastRecipient.broadcast_id == UUID(body["id"])
                    )
                )
            ).all()
        )
    assert {recipient.status for recipient in recipients} == {BroadcastRecipientStatus.SENT}


async def test_broadcast_recipient_error_does_not_stop_others(
    client: AsyncClient, superadmin: dict, session_factory, telegram
) -> None:
    """Ошибка доставки одному получателю: остальные отправлены, он попал в failed."""
    workspace, assistant = await setup(client, superadmin, with_token=True)
    await add_bot_user(session_factory, assistant_id=assistant["id"], telegram_user_id=1201)
    await add_bot_user(session_factory, assistant_id=assistant["id"], telegram_user_id=1202)
    telegram.failing_chat_ids = {1201}
    response = await client.post(
        f"/api/v1/workspaces/{workspace['id']}/assistants/{assistant['id']}/broadcasts",
        json={"text": "Распродажа"},
        headers=auth_headers(superadmin["token"]),
    )
    assert response.status_code == 201, response.text
    created = response.json()
    detail = await client.get(
        f"/api/v1/workspaces/{workspace['id']}/assistants/{assistant['id']}"
        f"/broadcasts/{created['id']}",
        headers=auth_headers(superadmin["token"]),
    )
    body = detail.json()
    assert body["status"] == "done"
    assert (body["total"], body["sent"], body["failed"], body["blocked"]) == (2, 1, 1, 0)
    assert telegram.messages_to(1201) == []
    assert telegram.messages_to(1202) == ["Распродажа"]

    async with session_factory() as session:
        failed = await session.scalar(
            select(BroadcastRecipient).where(
                BroadcastRecipient.broadcast_id == UUID(body["id"]),
                BroadcastRecipient.status == BroadcastRecipientStatus.FAILED,
            )
        )
    assert failed.error and "chat not found" in failed.error


async def test_broadcast_enqueue_failure_does_not_leave_queued(
    client: AsyncClient, superadmin: dict, session_factory, app
) -> None:
    """Очередь недоступна: 503 и рассылка сразу failed, а не висит в queued."""
    workspace, assistant = await setup(client, superadmin, with_token=True)
    await add_bot_user(session_factory, assistant_id=assistant["id"], telegram_user_id=1301)
    app.dependency_overrides[get_job_queue] = _BrokenQueue
    base = f"/api/v1/workspaces/{workspace['id']}/assistants/{assistant['id']}/broadcasts"
    response = await client.post(
        base,
        json={"text": "Не уйдёт"},
        headers=auth_headers(superadmin["token"]),
    )
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "queue_unavailable"

    listing = await client.get(base, headers=auth_headers(superadmin["token"]))
    assert [item["status"] for item in listing.json()] == ["failed"]

    # failed не блокирует новый запуск: лимит 1/час считается только по живым рассылкам.
    app.dependency_overrides[get_job_queue] = _AcceptingQueue
    retried = await client.post(
        base,
        json={"text": "Уйдёт со второй попытки"},
        headers=auth_headers(superadmin["token"]),
    )
    assert retried.status_code == 201, retried.text
    assert retried.json()["status"] == "queued"


async def test_recover_stale_broadcasts_sends_only_pending(
    client: AsyncClient, superadmin: dict, session_factory, telegram, worker_deps, job_queue
) -> None:
    """Зависшая рассылка возвращается в очередь и не дублирует доставленное."""
    _, assistant = await setup(client, superadmin, with_token=True)
    await add_bot_user(session_factory, assistant_id=assistant["id"], telegram_user_id=1401)
    await add_bot_user(session_factory, assistant_id=assistant["id"], telegram_user_id=1402)
    stale = utcnow() - timedelta(minutes=30)
    broadcast_id = await add_broadcast_with_recipients(
        session_factory,
        assistant_id=assistant["id"],
        status=BroadcastStatus.SENDING,
        text="Досылка",
        recipients=[
            (1401, BroadcastRecipientStatus.SENT),
            (1402, BroadcastRecipientStatus.PENDING),
        ],
        created_at=stale,
        started_at=stale,
    )

    await recover_stale_broadcasts({"deps": worker_deps})

    assert telegram.messages_to(1401) == []  # уже доставленное не повторяем
    assert telegram.messages_to(1402) == ["Досылка"]
    assert len(job_queue.jobs("send_broadcast")) == 1
    async with session_factory() as session:
        broadcast = await session.get(Broadcast, broadcast_id)
    assert broadcast.status == BroadcastStatus.DONE
    assert broadcast.sent == 1


async def test_recover_stale_broadcasts_skips_fresh(
    client: AsyncClient, superadmin: dict, session_factory, telegram, worker_deps, job_queue
) -> None:
    """Свежая рассылка в queued не трогается: задачу могли ещё не взять в работу."""
    _, assistant = await setup(client, superadmin, with_token=True)
    await add_bot_user(session_factory, assistant_id=assistant["id"], telegram_user_id=1501)
    broadcast_id = await add_broadcast_with_recipients(
        session_factory,
        assistant_id=assistant["id"],
        status=BroadcastStatus.QUEUED,
        text="Ещё в очереди",
        recipients=[(1501, BroadcastRecipientStatus.PENDING)],
    )

    await recover_stale_broadcasts({"deps": worker_deps})

    assert job_queue.jobs("send_broadcast") == []
    assert telegram.messages_to(1501) == []
    async with session_factory() as session:
        broadcast = await session.get(Broadcast, broadcast_id)
    assert broadcast.status == BroadcastStatus.QUEUED


def test_worker_registers_all_models() -> None:
    """Воркер поднимает подмножество приложения: все таблицы обязаны попасть в metadata.

    Без таблицы users flush рассылки падал с NoReferencedTableError и она висела в queued.
    """
    code = (
        "import app.workers.main\n"
        "from app.core.db import Base\n"
        "print(' '.join(sorted(Base.metadata.tables)))\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", code],
        cwd=Path(__file__).resolve().parents[1],
        capture_output=True,
        text=True,
        check=True,
    )
    assert result.stdout.split() == sorted(Base.metadata.tables)
    assert "users" in result.stdout.split()
