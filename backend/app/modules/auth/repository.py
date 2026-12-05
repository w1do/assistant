"""Чтение и запись refresh-сессий."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.auth.models import EmailConfirmationToken, RefreshToken


async def create_refresh_token(
    session: AsyncSession,
    *,
    user_id: UUID,
    token_hash: str,
    remember: bool,
    expires_at: datetime,
    user_agent: str | None = None,
    ip: str | None = None,
) -> RefreshToken:
    record = RefreshToken(
        user_id=user_id,
        token_hash=token_hash,
        remember=remember,
        expires_at=expires_at,
        user_agent=user_agent[:512] if user_agent else None,
        ip=ip[:64] if ip else None,
    )
    session.add(record)
    await session.flush()
    return record


async def get_by_hash(session: AsyncSession, token_hash: str) -> RefreshToken | None:
    return await session.scalar(select(RefreshToken).where(RefreshToken.token_hash == token_hash))


async def revoke(session: AsyncSession, record: RefreshToken, *, revoked_at: datetime) -> None:
    record.revoked_at = revoked_at
    await session.flush()


async def create_confirmation_token(
    session: AsyncSession,
    *,
    user_id: UUID,
    token_hash: str,
    expires_at: datetime,
) -> EmailConfirmationToken:
    record = EmailConfirmationToken(
        user_id=user_id,
        token_hash=token_hash,
        expires_at=expires_at,
    )
    session.add(record)
    await session.flush()
    return record


async def get_confirmation_token(
    session: AsyncSession, token_hash: str
) -> EmailConfirmationToken | None:
    return await session.scalar(
        select(EmailConfirmationToken).where(EmailConfirmationToken.token_hash == token_hash)
    )


async def invalidate_confirmation_tokens(
    session: AsyncSession, user_id: UUID, *, used_at: datetime
) -> None:
    records = await session.scalars(
        select(EmailConfirmationToken).where(
            EmailConfirmationToken.user_id == user_id,
            EmailConfirmationToken.used_at.is_(None),
        )
    )
    for record in records:
        record.used_at = used_at
    await session.flush()
