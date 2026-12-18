"""Сервис конструктора сценариев: CRUD, публикация, история и активация."""

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.errors import (
    ActivationOrderError,
    NotFoundError,
    ScenarioInvalidError,
    ScenarioLimitReachedError,
    ScenarioNodesLimitReachedError,
    ScenarioNotPublishedError,
    ScenarioReadOnlyError,
)
from app.modules.scenarios import repository
from app.modules.scenarios.models import Scenario, ScenarioActivation, ScenarioVersion
from app.modules.scenarios.schemas import (
    ScenarioActivationRead,
    ScenarioCreate,
    ScenarioDetail,
    ScenarioRead,
    ScenarioUpdate,
    ScenarioVersionRead,
    parse_graph,
)
from app.modules.scenarios.validation import validate_graph
from app.modules.users.models import User
from app.modules.workspaces.models import Workspace
from app.shared.enums import ScenarioStatus
from app.shared.pagination import Page, PageParams, paginate
from app.shared.unit_of_work import UnitOfWork


def scenario_read(scenario: Scenario) -> ScenarioRead:
    return ScenarioRead(
        id=scenario.id,
        workspace_id=scenario.workspace_id,
        name=scenario.name,
        status=scenario.status,
        current_version=scenario.current_version,
        priority=scenario.priority,
        triggers=list(scenario.triggers or ()),
        is_read_only=scenario.is_read_only,
        created_by_id=scenario.created_by_id,
        created_at=scenario.created_at,
        updated_at=scenario.updated_at,
    )


async def sync_read_only(
    session: AsyncSession, *, workspace_id: UUID, settings: Settings | None = None
) -> None:
    """Держит флаг read-only в согласии с лимитом: сверх лимита — только чтение.

    Редактируемыми остаются первые по порядку библиотеки (приоритет оператора, затем
    время создания): при понижении лимита лишние сценарии не удаляются, а блокируются.
    """
    config = settings or get_settings()
    scenario_ids = await repository.list_scenario_ids(session, workspace_id)
    limit = max(config.scenario_limit, 0)
    within, over = scenario_ids[:limit], scenario_ids[limit:]
    async with UnitOfWork(session):
        await repository.set_read_only(
            session, workspace_id=workspace_id, scenario_ids=within, is_read_only=False
        )
    async with UnitOfWork(session):
        await repository.set_read_only(
            session, workspace_id=workspace_id, scenario_ids=over, is_read_only=True
        )


async def scenario_detail(session: AsyncSession, scenario: Scenario) -> ScenarioDetail:
    """Сценарий с черновиком, активной версией и предупреждениями валидатора."""
    active = None
    if scenario.current_version:
        version = await repository.get_version(
            session, scenario_id=scenario.id, version_number=scenario.current_version
        )
        if version is not None:
            active = parse_graph(version.graph)
    draft = parse_graph(scenario.draft_graph)
    return ScenarioDetail(
        **scenario_read(scenario).model_dump(),
        draft_graph=draft,
        active_graph=active,
        validation=validate_graph(draft),
    )


def version_read(version) -> ScenarioVersionRead:
    return ScenarioVersionRead(
        id=version.id,
        scenario_id=version.scenario_id,
        version_number=version.version_number,
        graph=parse_graph(version.graph),
        created_by_id=version.created_by_id,
        created_at=version.created_at,
    )


def activation_read(activation: ScenarioActivation, scenario: Scenario) -> ScenarioActivationRead:
    return ScenarioActivationRead(
        id=activation.id,
        workspace_id=activation.workspace_id,
        assistant_id=activation.assistant_id,
        scenario_id=activation.scenario_id,
        scenario_name=scenario.name,
        scenario_status=scenario.status,
        position=activation.position,
        is_enabled=activation.is_enabled,
        created_at=activation.created_at,
    )


async def get_scenario_or_404(
    session: AsyncSession,
    *,
    workspace_id: UUID,
    scenario_id: UUID,
    settings: Settings | None = None,
) -> Scenario:
    await sync_read_only(session, workspace_id=workspace_id, settings=settings)
    scenario = await repository.get_scenario(
        session, workspace_id=workspace_id, scenario_id=scenario_id
    )
    if scenario is None:
        raise NotFoundError("Сценарий не найден")
    return scenario


async def list_scenarios(
    session: AsyncSession,
    workspace_id: UUID,
    params: PageParams,
    status: ScenarioStatus | None = None,
    settings: Settings | None = None,
) -> Page[ScenarioRead]:
    await sync_read_only(session, workspace_id=workspace_id, settings=settings)
    page: Page[Scenario] = await paginate(
        session, repository.scenarios_stmt(workspace_id, status), params
    )
    return Page(
        items=[scenario_read(scenario) for scenario in page.items],
        total=page.total,
        page=page.page,
        page_size=page.page_size,
    )


async def create_scenario(
    session: AsyncSession,
    *,
    workspace: Workspace,
    user: User,
    payload: ScenarioCreate,
    settings: Settings | None = None,
) -> Scenario:
    """Создание сценария: библиотека не может выйти за лимит сценариев тарифа."""
    config = settings or get_settings()
    current = await repository.count_scenarios(session, workspace.id)
    if current >= config.scenario_limit:
        raise ScenarioLimitReachedError(
            f"В библиотеке уже {current} сценариев, лимит тарифа — {config.scenario_limit}. "
            "Удалите лишние сценарии или смените тариф",
            details={"limit": config.scenario_limit, "current": current},
        )
    async with UnitOfWork(session):
        return await repository.create_scenario(
            session,
            workspace_id=workspace.id,
            name=payload.name,
            priority=payload.priority,
            triggers=payload.triggers,
            status=ScenarioStatus.DRAFT,
            created_by_id=user.id,
        )


async def update_scenario(
    session: AsyncSession,
    scenario: Scenario,
    payload: ScenarioUpdate,
    settings: Settings | None = None,
) -> Scenario:
    """Правка черновика: граф сохраняется даже с ошибками, публикация их не пропустит."""
    config = settings or get_settings()
    if scenario.is_read_only:
        raise ScenarioReadOnlyError()
    if payload.graph is not None and len(payload.graph.nodes) > config.scenario_nodes_limit:
        raise ScenarioNodesLimitReachedError(
            f"В графе {len(payload.graph.nodes)} нод, лимит тарифа — {config.scenario_nodes_limit}",
            details={"limit": config.scenario_nodes_limit, "current": len(payload.graph.nodes)},
        )
    changes = payload.model_dump(exclude_unset=True, exclude={"graph"})
    async with UnitOfWork(session):
        if "name" in changes:
            scenario.name = changes["name"]
        if "priority" in changes:
            scenario.priority = changes["priority"]
        if "triggers" in changes:
            scenario.triggers = changes["triggers"]
        if "graph" in payload.model_fields_set:
            graph = payload.graph
            scenario.draft_graph = graph.model_dump(mode="json") if graph is not None else None
        await session.flush()
    return scenario


async def delete_scenario(session: AsyncSession, scenario: Scenario) -> None:
    async with UnitOfWork(session):
        await repository.delete_scenario(session, scenario)


async def publish_scenario(session: AsyncSession, scenario: Scenario, *, user: User) -> Scenario:
    """Публикация: валидатор блокирует граф с ошибками, версия становится неизменяемой."""
    if scenario.is_read_only:
        raise ScenarioReadOnlyError()
    draft = parse_graph(scenario.draft_graph)
    issues = validate_graph(draft)
    if issues:
        raise ScenarioInvalidError(details=[issue.model_dump() for issue in issues])
    assert draft is not None
    version_number = await repository.next_version_number(session, scenario.id)
    async with UnitOfWork(session):
        await repository.create_version(
            session,
            scenario_id=scenario.id,
            workspace_id=scenario.workspace_id,
            version_number=version_number,
            graph=draft.model_dump(mode="json"),
            created_by_id=user.id,
        )
        scenario.current_version = version_number
        scenario.status = ScenarioStatus.PUBLISHED
        await session.flush()
    return scenario


async def rollback_scenario(
    session: AsyncSession, scenario: Scenario, version_number: int
) -> Scenario:
    """Откат переключает активную версию, история версий не перезаписывается."""
    if scenario.is_read_only:
        raise ScenarioReadOnlyError()
    version = await repository.get_version(
        session, scenario_id=scenario.id, version_number=version_number
    )
    if version is None:
        raise NotFoundError("Версия сценария не найдена")
    async with UnitOfWork(session):
        scenario.current_version = version_number
        scenario.status = ScenarioStatus.PUBLISHED
        await session.flush()
    return scenario


async def list_versions(
    session: AsyncSession, scenario: Scenario, params: PageParams
) -> Page[ScenarioVersionRead]:
    page: Page[ScenarioVersion] = await paginate(
        session, repository.versions_stmt(scenario.id), params
    )
    return Page(
        items=[version_read(version) for version in page.items],
        total=page.total,
        page=page.page,
        page_size=page.page_size,
    )


async def list_activations(
    session: AsyncSession,
    *,
    workspace_id: UUID,
    assistant_id: UUID,
    params: PageParams | None = None,
) -> list[ScenarioActivationRead]:
    rows = await repository.list_activations(
        session, workspace_id=workspace_id, assistant_id=assistant_id, params=params
    )
    return [activation_read(activation, scenario) for activation, scenario in rows]


async def activate_scenario(
    session: AsyncSession,
    *,
    assistant_id: UUID,
    scenario: Scenario,
    allow_draft: bool = False,
) -> ScenarioActivation:
    """Включает сценарий у ассистента; уже активированный — включает без дубля."""
    if scenario.status is not ScenarioStatus.PUBLISHED and not allow_draft:
        raise ScenarioNotPublishedError()
    existing = await repository.get_activation(
        session, assistant_id=assistant_id, scenario_id=scenario.id
    )
    if existing is not None:
        async with UnitOfWork(session):
            existing.is_enabled = True
            await session.flush()
        return existing
    position = await repository.next_activation_position(session, assistant_id)
    async with UnitOfWork(session):
        return await repository.create_activation(
            session,
            workspace_id=scenario.workspace_id,
            assistant_id=assistant_id,
            scenario_id=scenario.id,
            position=position,
        )


async def get_activation_or_404(
    session: AsyncSession, *, assistant_id: UUID, scenario_id: UUID
) -> ScenarioActivation:
    activation = await repository.get_activation(
        session, assistant_id=assistant_id, scenario_id=scenario_id
    )
    if activation is None:
        raise NotFoundError("Сценарий не активирован у ассистента")
    return activation


async def set_activation_enabled(
    session: AsyncSession, activation: ScenarioActivation, *, is_enabled: bool
) -> ScenarioActivation:
    async with UnitOfWork(session):
        activation.is_enabled = is_enabled
        await session.flush()
    return activation


async def reorder_activations(
    session: AsyncSession,
    *,
    workspace_id: UUID,
    assistant_id: UUID,
    scenario_ids: list[UUID],
) -> list[ScenarioActivationRead]:
    """Пакетно задаёт порядок приоритета; список должен содержать все активации бота."""
    rows = await repository.list_activations(
        session, workspace_id=workspace_id, assistant_id=assistant_id
    )
    by_scenario = {activation.scenario_id: activation for activation, _ in rows}
    if len(scenario_ids) != len(by_scenario) or set(scenario_ids) != set(by_scenario):
        raise ActivationOrderError()
    async with UnitOfWork(session):
        for position, scenario_id in enumerate(scenario_ids):
            by_scenario[scenario_id].position = position
        await session.flush()
    return await list_activations(session, workspace_id=workspace_id, assistant_id=assistant_id)


async def apply_scenario(
    session: AsyncSession, *, scenario: Scenario, assistant_id: UUID
) -> ScenarioActivation:
    """Применяет черновик к ассистенту: активация без публикации и без новой версии.

    Маршрутизация учитывает только опубликованные сценарии, поэтому применение
    черновика безопасно: публикация остаётся отдельным действием оператора.
    """
    return await activate_scenario(
        session, assistant_id=assistant_id, scenario=scenario, allow_draft=True
    )
