"""Задачи публичного API: атомарный захват задания и закрытие зависших задач."""

from datetime import timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import get_settings
from app.modules.assistants.models import Assistant
from app.modules.billing.models import BalanceTransaction
from app.modules.chat.models import Conversation, Message, RequestLog
from app.modules.public_api.models import ApiKey
from app.modules.users.models import User
from app.modules.workspaces.models import Workspace
from app.shared.enums import BalanceTransactionKind, Channel, MessageRole, RequestStatus
from app.shared.time import utcnow
from app.workers import tasks


@pytest.fixture(autouse=True)
def api_task_env(monkeypatch) -> None:
    monkeypatch.setenv("OPENCODE_GO_BASE_URL", "https://llm.test/v1")
    monkeypatch.setenv("OPENCODE_GO_API_KEY", "global-key")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


async def seed_pending_task(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    balance_minor: int = 0,
    status: RequestStatus = RequestStatus.PENDING,
    created_at=None,
) -> tuple[UUID, UUID]:
    async with session_factory() as session:
        user = User(
            email=f"api-{uuid4()}@example.com",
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
            balance_minor=balance_minor,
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
        log = RequestLog(
            workspace_id=workspace.id,
            assistant_id=assistant.id,
            api_key_id=api_key.id,
            channel=Channel.API,
            external_user_id="avito-user-1",
            question="Сколько идёт доставка?",
            status=status,
            created_at=created_at or utcnow(),
        )
        session.add(log)
        await session.commit()
        return workspace.id, log.id


async def stored_state(
    session_factory: async_sessionmaker[AsyncSession], workspace_id: UUID, log_id: UUID
) -> tuple[int, int, RequestStatus, str | None, int, int]:
    async with session_factory() as session:
        workspace = await session.get(Workspace, workspace_id)
        assert workspace is not None
        log = await session.get(RequestLog, log_id)
        assert log is not None
        charges = await session.scalar(
            select(func.count())
            .select_from(BalanceTransaction)
            .where(BalanceTransaction.kind == BalanceTransactionKind.CHARGE)
        )
        user_messages = await session.scalar(
            select(func.count())
            .select_from(Message)
            .join(Conversation, Conversation.id == Message.conversation_id)
            .where(Message.role == MessageRole.USER)
        )
    return (
        workspace.balance_minor,
        charges or 0,
        log.status,
        log.error_code,
        user_messages or 0,
        log.charged_minor,
    )


async def test_repeated_delivery_of_task_charges_once(
    session_factory: async_sessionmaker[AsyncSession],
    worker_deps,
    chat,
    billing_enforced,
) -> None:
    """Вторая доставка того же задания не начинает работу и не списывает цену."""
    workspace_id, log_id = await seed_pending_task(session_factory, balance_minor=100)

    await tasks.process_api_request({"deps": worker_deps}, str(log_id))
    await tasks.process_api_request({"deps": worker_deps}, str(log_id))

    balance, charges, status, error_code, user_messages, charged = await stored_state(
        session_factory, workspace_id, log_id
    )
    assert (balance, charges, status, error_code, charged) == (
        90,
        1,
        RequestStatus.SUCCEEDED,
        None,
        10,
    )
    assert user_messages == 1


async def test_task_already_claimed_is_left_alone(
    session_factory: async_sessionmaker[AsyncSession],
    worker_deps,
    chat,
    billing_enforced,
) -> None:
    """Задание в статусе processing не перехватывается повторно."""
    workspace_id, log_id = await seed_pending_task(
        session_factory, balance_minor=100, status=RequestStatus.PROCESSING
    )

    await tasks.process_api_request({"deps": worker_deps}, str(log_id))

    balance, charges, status, error_code, _, _ = await stored_state(
        session_factory, workspace_id, log_id
    )
    assert (balance, charges, status, error_code) == (
        100,
        0,
        RequestStatus.PROCESSING,
        None,
    )


async def test_cron_closes_stale_api_tasks(
    session_factory: async_sessionmaker[AsyncSession], worker_deps
) -> None:
    ttl = get_settings().api_task_ttl_minutes
    stale_at = utcnow() - timedelta(minutes=ttl + 1)
    _, stale_pending = await seed_pending_task(session_factory, created_at=stale_at)
    _, stale_processing = await seed_pending_task(
        session_factory, status=RequestStatus.PROCESSING, created_at=stale_at
    )
    _, fresh = await seed_pending_task(session_factory)

    await tasks.fail_stale_api_tasks({"deps": worker_deps})

    async with session_factory() as session:
        statuses = {}
        for log_id in (stale_pending, stale_processing, fresh):
            log = await session.get(RequestLog, log_id)
            assert log is not None
            statuses[log_id] = (log.status, log.error_code)
    assert statuses[stale_pending] == (RequestStatus.FAILED, "timeout")
    assert statuses[stale_processing] == (RequestStatus.FAILED, "timeout")
    assert statuses[fresh] == (RequestStatus.PENDING, None)


async def test_unexpected_error_is_logged_without_internal_details(
    session_factory: async_sessionmaker[AsyncSession],
    worker_deps,
    chat,
    billing_enforced,
) -> None:
    """Неожиданная ошибка видна в журнале как «Внутренняя ошибка», её текст — только в логе."""
    workspace_id, log_id = await seed_pending_task(session_factory, balance_minor=100)
    chat.error = RuntimeError("SELECT * FROM users WHERE secret = 'x'")

    await tasks.process_api_request({"deps": worker_deps}, str(log_id))

    async with session_factory() as session:
        log = await session.get(RequestLog, log_id)
        assert log is not None
        charges = await session.scalar(
            select(func.count())
            .select_from(BalanceTransaction)
            .where(BalanceTransaction.kind == BalanceTransactionKind.CHARGE)
        )
    assert (log.status, log.error_code, log.error_message) == (
        RequestStatus.FAILED,
        "internal_error",
        "Внутренняя ошибка",
    )
    assert charges == 0
    balance, _, _, _, _, _ = await stored_state(session_factory, workspace_id, log_id)
    assert balance == 100
