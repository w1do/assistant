"""HTTP-эндпоинты журнала действий: панель аккаунта и админка супер-администратора."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from app.core.rbac import SessionDep, SuperAdmin, WorkspaceAdmin
from app.modules.audit import service
from app.modules.audit.schemas import AuditLogRead
from app.shared.pagination import PageParams, page_params

router = APIRouter(prefix="/api/v1/workspaces", tags=["audit"])
admin_router = APIRouter(prefix="/api/v1/admin", tags=["admin"])


@router.get("/{workspace_id}/audit-logs", response_model=list[AuditLogRead])
async def list_workspace_audit_logs(
    access: WorkspaceAdmin,
    session: SessionDep,
    params: Annotated[PageParams, Depends(page_params)],
    action: Annotated[str | None, Query(max_length=64)] = None,
    target_type: Annotated[str | None, Query(max_length=64)] = None,
) -> list[AuditLogRead]:
    """Журнал действий аккаунта: новые первыми, с отбором по действию и типу цели."""
    return await service.list_audit_logs(
        session,
        params,
        workspace_id=access.workspace.id,
        action=action,
        target_type=target_type,
    )


@admin_router.get("/audit-logs", response_model=list[AuditLogRead])
async def list_all_audit_logs(
    session: SessionDep,
    admin: SuperAdmin,
    params: Annotated[PageParams, Depends(page_params)],
    workspace_id: Annotated[UUID | None, Query()] = None,
    action: Annotated[str | None, Query(max_length=64)] = None,
) -> list[AuditLogRead]:
    """Журнал действий платформы: все аккаунты и глобальные записи, новые первыми."""
    return await service.list_audit_logs(session, params, workspace_id=workspace_id, action=action)
