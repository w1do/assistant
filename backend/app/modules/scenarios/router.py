"""HTTP-эндпоинты конструктора сценариев ответов."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response, status

from app.core.config import get_settings
from app.core.rbac import SessionDep, WorkspaceAdmin, WorkspaceMember
from app.modules.assistants.service import get_assistant_or_404
from app.modules.scenarios import generation, service
from app.modules.scenarios.schemas import (
    ScenarioActivationOrderUpdate,
    ScenarioActivationRead,
    ScenarioActivationUpdate,
    ScenarioApplyRequest,
    ScenarioApplyResult,
    ScenarioCreate,
    ScenarioDetail,
    ScenarioGeneratedDraft,
    ScenarioGenerateRequest,
    ScenarioRead,
    ScenarioTemplateRead,
    ScenarioUpdate,
    ScenarioVersionRead,
)
from app.modules.scenarios.service import get_scenario_or_404
from app.shared.enums import ScenarioStatus
from app.shared.llm.deps import ChatClientFactoryDep
from app.shared.pagination import PageParams, page_params

router = APIRouter(prefix="/api/v1/workspaces", tags=["scenarios"])


@router.get("/{workspace_id}/scenarios", response_model=list[ScenarioRead])
async def list_scenarios(
    access: WorkspaceMember,
    session: SessionDep,
    params: Annotated[PageParams, Depends(page_params)],
    status_filter: Annotated[ScenarioStatus | None, Query(alias="status")] = None,
) -> list[ScenarioRead]:
    page = await service.list_scenarios(session, access.workspace.id, params, status_filter)
    return page.items


@router.get("/{workspace_id}/scenarios/templates", response_model=list[ScenarioTemplateRead])
async def list_scenario_templates(access: WorkspaceMember) -> list[ScenarioTemplateRead]:
    """Каталог заготовок для UI: промпты и готовые графы без вызова LLM."""
    return generation.list_templates()


@router.post(
    "/{workspace_id}/scenarios/generate",
    response_model=ScenarioGeneratedDraft,
    status_code=status.HTTP_201_CREATED,
)
async def generate_scenario(
    payload: ScenarioGenerateRequest,
    access: WorkspaceAdmin,
    session: SessionDep,
    chat_factory: ChatClientFactoryDep,
) -> ScenarioGeneratedDraft:
    """AI-генерация черновика: результат всегда сохраняется как draft, без публикации."""
    return await generation.generate_scenario_draft(
        session,
        workspace=access.workspace,
        user=access.user,
        payload=payload,
        chat_factory=chat_factory,
        settings=get_settings(),
    )


@router.post(
    "/{workspace_id}/scenarios",
    response_model=ScenarioDetail,
    status_code=status.HTTP_201_CREATED,
)
async def create_scenario(
    payload: ScenarioCreate,
    access: WorkspaceAdmin,
    session: SessionDep,
) -> ScenarioDetail:
    scenario = await service.create_scenario(
        session, workspace=access.workspace, user=access.user, payload=payload
    )
    return await service.scenario_detail(session, scenario)


@router.post(
    "/{workspace_id}/scenarios/{scenario_id}/apply",
    response_model=ScenarioApplyResult,
)
async def apply_scenario(
    payload: ScenarioApplyRequest,
    access: WorkspaceAdmin,
    session: SessionDep,
    scenario_id: UUID,
) -> ScenarioApplyResult:
    """Применяет черновик к ассистенту: активация без публикации новой версии."""
    await get_assistant_or_404(
        session, workspace_id=access.workspace.id, assistant_id=payload.assistant_id
    )
    scenario = await get_scenario_or_404(
        session, workspace_id=access.workspace.id, scenario_id=scenario_id
    )
    activation = await service.apply_scenario(
        session, scenario=scenario, assistant_id=payload.assistant_id
    )
    return ScenarioApplyResult(
        scenario=await service.scenario_detail(session, scenario),
        activation=service.activation_read(activation, scenario),
    )


@router.get("/{workspace_id}/scenarios/{scenario_id}", response_model=ScenarioDetail)
async def get_scenario(
    access: WorkspaceMember, session: SessionDep, scenario_id: UUID
) -> ScenarioDetail:
    scenario = await get_scenario_or_404(
        session, workspace_id=access.workspace.id, scenario_id=scenario_id
    )
    return await service.scenario_detail(session, scenario)


@router.patch("/{workspace_id}/scenarios/{scenario_id}", response_model=ScenarioDetail)
async def update_scenario(
    payload: ScenarioUpdate,
    access: WorkspaceAdmin,
    session: SessionDep,
    scenario_id: UUID,
) -> ScenarioDetail:
    scenario = await get_scenario_or_404(
        session, workspace_id=access.workspace.id, scenario_id=scenario_id
    )
    scenario = await service.update_scenario(session, scenario, payload)
    return await service.scenario_detail(session, scenario)


@router.delete("/{workspace_id}/scenarios/{scenario_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_scenario(
    access: WorkspaceAdmin, session: SessionDep, scenario_id: UUID
) -> Response:
    scenario = await get_scenario_or_404(
        session, workspace_id=access.workspace.id, scenario_id=scenario_id
    )
    await service.delete_scenario(session, scenario)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/{workspace_id}/scenarios/{scenario_id}/publish", response_model=ScenarioDetail)
async def publish_scenario(
    access: WorkspaceAdmin, session: SessionDep, scenario_id: UUID
) -> ScenarioDetail:
    scenario = await get_scenario_or_404(
        session, workspace_id=access.workspace.id, scenario_id=scenario_id
    )
    scenario = await service.publish_scenario(session, scenario, user=access.user)
    return await service.scenario_detail(session, scenario)


@router.get(
    "/{workspace_id}/scenarios/{scenario_id}/versions",
    response_model=list[ScenarioVersionRead],
)
async def list_scenario_versions(
    access: WorkspaceMember,
    session: SessionDep,
    scenario_id: UUID,
    params: Annotated[PageParams, Depends(page_params)],
) -> list[ScenarioVersionRead]:
    scenario = await get_scenario_or_404(
        session, workspace_id=access.workspace.id, scenario_id=scenario_id
    )
    page = await service.list_versions(session, scenario, params)
    return page.items


@router.post(
    "/{workspace_id}/scenarios/{scenario_id}/versions/{version_number}/rollback",
    response_model=ScenarioDetail,
)
async def rollback_scenario(
    access: WorkspaceAdmin,
    session: SessionDep,
    scenario_id: UUID,
    version_number: int,
) -> ScenarioDetail:
    scenario = await get_scenario_or_404(
        session, workspace_id=access.workspace.id, scenario_id=scenario_id
    )
    scenario = await service.rollback_scenario(session, scenario, version_number)
    return await service.scenario_detail(session, scenario)


@router.get(
    "/{workspace_id}/assistants/{assistant_id}/scenarios",
    response_model=list[ScenarioActivationRead],
)
async def list_assistant_scenarios(
    access: WorkspaceMember,
    session: SessionDep,
    assistant_id: UUID,
    params: Annotated[PageParams, Depends(page_params)],
) -> list[ScenarioActivationRead]:
    await get_assistant_or_404(session, workspace_id=access.workspace.id, assistant_id=assistant_id)
    return await service.list_activations(
        session, workspace_id=access.workspace.id, assistant_id=assistant_id, params=params
    )


@router.post(
    "/{workspace_id}/assistants/{assistant_id}/scenarios/{scenario_id}",
    response_model=ScenarioActivationRead,
    status_code=status.HTTP_201_CREATED,
)
async def activate_assistant_scenario(
    access: WorkspaceAdmin,
    session: SessionDep,
    assistant_id: UUID,
    scenario_id: UUID,
) -> ScenarioActivationRead:
    await get_assistant_or_404(session, workspace_id=access.workspace.id, assistant_id=assistant_id)
    scenario = await get_scenario_or_404(
        session, workspace_id=access.workspace.id, scenario_id=scenario_id
    )
    activation = await service.activate_scenario(
        session, assistant_id=assistant_id, scenario=scenario
    )
    return service.activation_read(activation, scenario)


@router.patch(
    "/{workspace_id}/assistants/{assistant_id}/scenarios/{scenario_id}",
    response_model=ScenarioActivationRead,
)
async def update_assistant_scenario(
    payload: ScenarioActivationUpdate,
    access: WorkspaceAdmin,
    session: SessionDep,
    assistant_id: UUID,
    scenario_id: UUID,
) -> ScenarioActivationRead:
    await get_assistant_or_404(session, workspace_id=access.workspace.id, assistant_id=assistant_id)
    scenario = await get_scenario_or_404(
        session, workspace_id=access.workspace.id, scenario_id=scenario_id
    )
    activation = await service.get_activation_or_404(
        session, assistant_id=assistant_id, scenario_id=scenario_id
    )
    activation = await service.set_activation_enabled(
        session, activation, is_enabled=payload.is_enabled
    )
    return service.activation_read(activation, scenario)


@router.put(
    "/{workspace_id}/assistants/{assistant_id}/scenarios/order",
    response_model=list[ScenarioActivationRead],
)
async def reorder_assistant_scenarios(
    payload: ScenarioActivationOrderUpdate,
    access: WorkspaceAdmin,
    session: SessionDep,
    assistant_id: UUID,
) -> list[ScenarioActivationRead]:
    await get_assistant_or_404(session, workspace_id=access.workspace.id, assistant_id=assistant_id)
    return await service.reorder_activations(
        session,
        workspace_id=access.workspace.id,
        assistant_id=assistant_id,
        scenario_ids=payload.scenario_ids,
    )
