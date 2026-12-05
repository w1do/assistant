"""Реактивация «не писал N дней» и очистка истёкших токенов."""

from datetime import timedelta
from uuid import UUID

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import get_settings
from app.modules.auth.models import EmailConfirmationToken, RefreshToken
from app.modules.engagement.models import BotUser
from app.modules.telegram.models import ProcessedUpdate
from app.shared.time import utcnow
from app.workers.tasks import cleanup_expired_tokens, reactivation_job
from tests.conftest import VALID_BOT_TOKEN, create_assistant, create_workspace


@pytest.fixture(autouse=True)
def webhook_env(monkeypatch) -> None:
    monkeypatch.setenv("TELEGRAM_WEBHOOK_BASE_URL", "https://panel.test")
    monkeypatch.setenv("OPENCODE_GO_BASE_URL", "https://llm.test/v1")
    monkeypatch.setenv("OPENCODE_GO_API_KEY", "global-key")
    get_settings.cache_clear()
    yield


async def add_bot_user(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    assistant_id: UUID,
    telegram_user_id: int,
    last_message_at=None,
    is_blocked: bool = False,
) -> BotUser:
    async with session_factory() as session:
        bot_user = BotUser(
            assistant_id=assistant_id,
            telegram_user_id=telegram_user_id,
            username=f"user{telegram_user_id}",
            last_message_at=last_message_at,
            is_blocked=is_blocked,
        )
        session.add(bot_user)
        await session.commit()
        return bot_user


async def test_reactivation_sends_once_and_skips_blocked(
    client: AsyncClient, superadmin: dict, session_factory, telegram, worker_deps
) -> None:
    workspace = await create_workspace(client, superadmin["token"], "Реактивация")
    assistant_data = await create_assistant(
        client,
        superadmin["token"],
        workspace["id"],
        name="Помощник",
        bot_token=VALID_BOT_TOKEN,
        reactivation_enabled=True,
        reactivation_days=14,
        reactivation_text="Возвращайтесь, мы скучаем!",
    )
    assistant_id = UUID(assistant_data["id"])
    stale = utcnow() - timedelta(days=30)
    await add_bot_user(
        session_factory,
        assistant_id=assistant_id,
        telegram_user_id=3001,
        last_message_at=stale,
    )
    await add_bot_user(
        session_factory,
        assistant_id=assistant_id,
        telegram_user_id=3002,
        last_message_at=stale,
        is_blocked=True,
    )
    await add_bot_user(
        session_factory,
        assistant_id=assistant_id,
        telegram_user_id=3003,
        last_message_at=utcnow(),
    )

    ctx = {"deps": worker_deps}
    await reactivation_job(ctx)
    await reactivation_job(ctx)

    assert telegram.messages_to(3001) == ["Возвращайтесь, мы скучаем!"]
    assert telegram.messages_to(3002) == []
    assert telegram.messages_to(3003) == []

    async with session_factory() as session:
        bot_user = await session.scalar(select(BotUser).where(BotUser.telegram_user_id == 3001))
    assert bot_user.last_reactivation_at is not None


async def test_reactivation_skips_disabled(
    client: AsyncClient, superadmin: dict, session_factory, telegram, worker_deps
) -> None:
    workspace = await create_workspace(client, superadmin["token"], "Без реактивации")
    assistant_data = await create_assistant(
        client,
        superadmin["token"],
        workspace["id"],
        bot_token=VALID_BOT_TOKEN,
    )
    await add_bot_user(
        session_factory,
        assistant_id=UUID(assistant_data["id"]),
        telegram_user_id=3101,
        last_message_at=utcnow() - timedelta(days=60),
    )
    await reactivation_job({"deps": worker_deps})
    assert telegram.messages_to(3101) == []


async def test_cleanup_removes_expired_tokens(
    session_factory: async_sessionmaker[AsyncSession], worker_deps
) -> None:
    now = utcnow()
    async with session_factory() as session:
        session.add(
            RefreshToken(
                user_id=UUID(int=1),
                token_hash="a" * 64,
                expires_at=now - timedelta(days=2),
                revoked_at=None,
            )
        )
        session.add(
            RefreshToken(
                user_id=UUID(int=2),
                token_hash="b" * 64,
                expires_at=now + timedelta(days=5),
                revoked_at=now - timedelta(days=2),
            )
        )
        fresh = RefreshToken(
            user_id=UUID(int=3),
            token_hash="c" * 64,
            expires_at=now + timedelta(days=5),
        )
        session.add(fresh)
        session.add(
            EmailConfirmationToken(
                user_id=UUID(int=1),
                token_hash="d" * 64,
                expires_at=now - timedelta(hours=1),
            )
        )
        session.add(
            EmailConfirmationToken(
                user_id=UUID(int=1),
                token_hash="e" * 64,
                expires_at=now + timedelta(hours=1),
            )
        )
        session.add(
            ProcessedUpdate(
                assistant_id=UUID(int=9),
                update_id=1,
                created_at=now - timedelta(days=10),
            )
        )
        await session.commit()

    # FK-ссылки на users/assistants в SQLite не проверяются, поэтому строки создаются.
    await cleanup_expired_tokens({"deps": worker_deps})

    async with session_factory() as session:
        refresh_hashes = set((await session.scalars(select(RefreshToken.token_hash))).all())
        confirmation_hashes = set(
            (await session.scalars(select(EmailConfirmationToken.token_hash))).all()
        )
        processed = list((await session.scalars(select(ProcessedUpdate))).all())
    assert refresh_hashes == {"c" * 64}
    assert confirmation_hashes == {"e" * 64}
    assert processed == []
