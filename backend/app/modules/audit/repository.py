"""Запросы журнала действий."""

from uuid import UUID

from sqlalchemy import Select, select

from app.modules.audit.models import AuditLog


def audit_logs_stmt(
    *,
    workspace_id: UUID | None = None,
    action: str | None = None,
    target_type: str | None = None,
) -> Select:
    """Записи журнала, новые первыми, с отбором по аккаунту, действию и типу цели."""
    stmt = select(AuditLog).order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
    if workspace_id is not None:
        stmt = stmt.where(AuditLog.workspace_id == workspace_id)
    if action is not None:
        stmt = stmt.where(AuditLog.action == action)
    if target_type is not None:
        stmt = stmt.where(AuditLog.target_type == target_type)
    return stmt
