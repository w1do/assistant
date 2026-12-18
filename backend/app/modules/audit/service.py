"""Сервис журнала действий: запись в транзакции вызывающего и чтение с фильтрами."""

from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.audit import repository
from app.modules.audit.models import AuditLog
from app.modules.audit.schemas import AuditLogRead
from app.modules.users.models import User
from app.shared.pagination import PageParams, paginate


def record_audit(
    session: AsyncSession,
    *,
    actor: User | None,
    workspace_id: UUID | None,
    action: str,
    target_type: str,
    target_id: str | None = None,
    details: dict[str, Any] | None = None,
) -> AuditLog:
    """Добавляет запись в текущую транзакцию; commit делает вызывающий.

    Значения ключей, пароли и прочие секреты в `details` не передаются: только
    идентификаторы, префиксы и безопасные снимки полей.
    """
    entry = AuditLog(
        workspace_id=workspace_id,
        actor_user_id=actor.id if actor is not None else None,
        actor_email=actor.email if actor is not None else None,
        action=action,
        target_type=target_type,
        target_id=target_id,
        details=details,
    )
    session.add(entry)
    return entry


async def list_audit_logs(
    session: AsyncSession,
    params: PageParams,
    *,
    workspace_id: UUID | None = None,
    action: str | None = None,
    target_type: str | None = None,
) -> list[AuditLogRead]:
    """Страница журнала: новые первыми, с отбором по аккаунту, действию и типу цели."""
    page = await paginate(
        session,
        repository.audit_logs_stmt(
            workspace_id=workspace_id, action=action, target_type=target_type
        ),
        params,
        converter=AuditLogRead,
    )
    return list(page.items)
