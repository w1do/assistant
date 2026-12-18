"""HTTP-эндпоинты модульной системы: каталог, установка и тумблеры ассистента."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends

from app.core.modules import service
from app.core.modules.models import InstalledModule
from app.core.modules.schemas import (
    AssistantModuleRead,
    AssistantModuleUpdate,
    InstalledModuleRead,
    ModuleCatalogRead,
    ModuleInstallRequest,
)
from app.core.modules.sources import CatalogEntry
from app.core.rbac import SessionDep, WorkspaceAdmin, WorkspaceMember
from app.modules.assistants.service import get_assistant_or_404
from app.shared.pagination import PageParams, page_params

router = APIRouter(prefix="/api/v1/workspaces", tags=["modules"])


def _catalog_read(entry: CatalogEntry, installed: InstalledModule | None) -> ModuleCatalogRead:
    manifest = entry.manifest
    return ModuleCatalogRead(
        key=entry.key,
        name=manifest.name,
        description=manifest.description,
        source=entry.source,
        available_version=manifest.version,
        core_api=manifest.core_api,
        frontend=manifest.frontend,
        scenario_nodes=list(manifest.scenario_nodes),
        installed=(
            InstalledModuleRead.model_validate(installed) if installed is not None else None
        ),
    )


def _assistant_module_read(key: str, enabled: bool, settings: dict) -> AssistantModuleRead:
    manifest = service.manifest_for(key)
    name = manifest.name if manifest is not None else key
    frontend = manifest.frontend if manifest is not None else None
    nodes = list(manifest.scenario_nodes) if manifest is not None else []
    return AssistantModuleRead(
        key=key,
        name=name,
        enabled=enabled,
        settings=dict(settings or {}),
        frontend=frontend,
        scenario_nodes=nodes,
    )


@router.get("/{workspace_id}/modules", response_model=list[ModuleCatalogRead])
async def get_modules(
    access: WorkspaceMember,
    session: SessionDep,
    params: Annotated[PageParams, Depends(page_params)],
) -> list[ModuleCatalogRead]:
    """Каталог модулей: локальные пакеты и проекты закрытого GitLab."""
    cards = await service.catalog_cards(session, access.workspace)
    start = params.offset
    return [
        _catalog_read(entry, installed)
        for entry, installed in cards[start : start + params.page_size]
    ]


@router.post("/{workspace_id}/modules/{key}/install", response_model=ModuleCatalogRead)
async def install_module(
    key: str,
    payload: ModuleInstallRequest,
    access: WorkspaceAdmin,
    session: SessionDep,
) -> ModuleCatalogRead:
    """Установка модуля на проект; повтор той же версии идемпотентен."""
    await service.install_module(
        session, access.workspace, key, version=payload.version, actor=access.user
    )
    entry, installed = await service.module_card(session, access.workspace, key)
    return _catalog_read(entry, installed)


@router.delete("/{workspace_id}/modules/{key}", response_model=ModuleCatalogRead)
async def uninstall_module(
    key: str, access: WorkspaceAdmin, session: SessionDep
) -> ModuleCatalogRead:
    """Снятие модуля с проекта: данные модуля сохраняются."""
    installed = await service.uninstall_module(session, access.workspace, key, actor=access.user)
    entry, _ = await service.module_card(session, access.workspace, key)
    return _catalog_read(entry, installed)


@router.get(
    "/{workspace_id}/assistants/{assistant_id}/modules",
    response_model=list[AssistantModuleRead],
)
async def get_assistant_modules(
    assistant_id: UUID,
    access: WorkspaceMember,
    session: SessionDep,
    params: Annotated[PageParams, Depends(page_params)],
) -> list[AssistantModuleRead]:
    """Модули ассистента: только установленные на проект, с тумблером и настройками."""
    assistant = await get_assistant_or_404(
        session, workspace_id=access.workspace.id, assistant_id=assistant_id
    )
    modules = await service.assistant_modules(session, assistant)
    start = params.offset
    return [
        _assistant_module_read(key, enabled, settings)
        for key, enabled, settings in modules[start : start + params.page_size]
    ]


@router.put(
    "/{workspace_id}/assistants/{assistant_id}/modules/{key}",
    response_model=AssistantModuleRead,
)
async def update_assistant_module(
    assistant_id: UUID,
    key: str,
    payload: AssistantModuleUpdate,
    access: WorkspaceAdmin,
    session: SessionDep,
) -> AssistantModuleRead:
    """Тумблер модуля у ассистента; выключение данные модуля не удаляет."""
    assistant = await get_assistant_or_404(
        session, workspace_id=access.workspace.id, assistant_id=assistant_id
    )
    row = await service.set_assistant_module(
        session,
        access.workspace,
        assistant,
        key,
        enabled=payload.enabled,
        settings=payload.settings,
        actor=access.user,
    )
    return _assistant_module_read(key, row.enabled, dict(row.settings or {}))
