"""Подтверждение email: выпуск токена и постановка письма в очередь."""

from datetime import timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.queue import JobQueue, safe_enqueue
from app.core.security import generate_refresh_token, hash_token
from app.modules.auth import repository
from app.modules.users.models import User
from app.shared.time import utcnow
from app.workers.jobs import JOB_SEND_CONFIRMATION_EMAIL


async def create_confirmation_token(
    session: AsyncSession, user: User, settings: Settings | None = None
) -> str:
    """Создаёт одноразовый токен и возвращает его сырое значение (в БД только хеш)."""
    config = settings or get_settings()
    token = generate_refresh_token()
    await repository.create_confirmation_token(
        session,
        user_id=user.id,
        token_hash=hash_token(token),
        expires_at=utcnow() + timedelta(hours=config.email_confirmation_ttl_hours),
    )
    return token


async def enqueue_confirmation_email(
    queue: JobQueue | None,
    settings: Settings,
    user: User,
    token: str,
) -> None:
    await safe_enqueue(
        queue,
        JOB_SEND_CONFIRMATION_EMAIL,
        to=user.email,
        full_name=user.full_name,
        token=token,
    )
