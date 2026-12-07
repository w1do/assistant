"""Ключи API ассистента: генерация, хеширование, отзыв и проверка запроса."""

import hashlib
import secrets
from dataclasses import dataclass
from datetime import timedelta
from typing import Annotated
from uuid import UUID

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_session
from app.core.errors import ForbiddenError, UnauthenticatedError
from app.modules.assistants.models import Assistant
from app.modules.public_api.models import ApiKey
from app.modules.workspaces.models import Workspace
from app.shared.time import utcnow

KEY_PREFIX = "ast_"
KEY_TOKEN_BYTES = 32
MASK_SEPARATOR = "…"
# Отметка использования пишется не чаще раза в минуту: не нагружаем базу каждым запросом.
LAST_USED_REFRESH = timedelta(minutes=1)

api_key_scheme = HTTPBearer(
    auto_error=False,
    scheme_name="AssistantApiKey",
    description="Ключ ассистента: `Authorization: Bearer ast_…`",
)

SessionDep = Annotated[AsyncSession, Depends(get_session)]


@dataclass(frozen=True)
class ApiIdentity:
    """Аутентифицированный запрос: ключ, его ассистент и аккаунт."""

    api_key: ApiKey
    assistant: Assistant
    workspace: Workspace


def generate_key_value() -> str:
    return f"{KEY_PREFIX}{secrets.token_urlsafe(KEY_TOKEN_BYTES)}"


def hash_key(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def key_prefix(value: str) -> str:
    return value[: len(KEY_PREFIX) + 4]


def key_last4(value: str) -> str:
    return value[-4:]


def mask_key(prefix: str, last4: str) -> str:
    return f"{prefix}{MASK_SEPARATOR}{last4}"


def new_api_key(assistant_id: UUID, *, created_by_id: UUID | None = None) -> tuple[ApiKey, str]:
    """Создаёт модель ключа и возвращает её вместе с единственным показом значения."""
    value = generate_key_value()
    api_key = ApiKey(
        assistant_id=assistant_id,
        key_hash=hash_key(value),
        prefix=key_prefix(value),
        last4=key_last4(value),
        created_by_id=created_by_id,
    )
    return api_key, value


async def get_api_identity(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(api_key_scheme)],
    session: SessionDep,
) -> ApiIdentity:
    """Bearer-ключ ассистента; неизвестный или отозванный ключ — 401 без раскрытия данных."""
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise UnauthenticatedError("Нужен ключ API в заголовке Authorization: Bearer")
    api_key = await session.scalar(
        select(ApiKey).where(ApiKey.key_hash == hash_key(credentials.credentials))
    )
    if api_key is None or not api_key.is_active:
        raise UnauthenticatedError("Неверный или отозванный ключ API")
    assistant = await session.get(Assistant, api_key.assistant_id)
    if assistant is None:
        raise UnauthenticatedError("Неверный или отозванный ключ API")
    if not assistant.api_enabled:
        raise ForbiddenError("Публичный API ассистента выключен", code="api_disabled")
    workspace = await session.get(Workspace, assistant.workspace_id)
    if workspace is None:
        raise UnauthenticatedError("Неверный или отозванный ключ API")
    now = utcnow()
    if api_key.last_used_at is None or now - api_key.last_used_at >= LAST_USED_REFRESH:
        api_key.last_used_at = now
        await session.commit()
    return ApiIdentity(api_key=api_key, assistant=assistant, workspace=workspace)


ApiIdentityDep = Annotated[ApiIdentity, Depends(get_api_identity)]
