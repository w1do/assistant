"""Запросы к таблицам сценариев."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import and_, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.scenarios.models import (
    IntentLog,
    Scenario,
    ScenarioActivation,
    ScenarioDialogState,
    ScenarioGeneration,
    ScenarioVersion,
)
from app.shared.enums import Channel, ScenarioStatus
from app.shared.pagination import PageParams


def scenarios_stmt(workspace_id: UUID, status: ScenarioStatus | None = None):
    stmt = select(Scenario).where(Scenario.workspace_id == workspace_id)
    if status is not None:
        stmt = stmt.where(Scenario.status == status)
    return stmt.order_by(Scenario.priority.desc(), Scenario.created_at.asc())


async def get_scenario(
    session: AsyncSession, *, workspace_id: UUID, scenario_id: UUID
) -> Scenario | None:
    return await session.scalar(
        select(Scenario).where(Scenario.id == scenario_id, Scenario.workspace_id == workspace_id)
    )


async def create_scenario(session: AsyncSession, **fields) -> Scenario:
    scenario = Scenario(**fields)
    session.add(scenario)
    await session.flush()
    return scenario


async def count_scenarios(session: AsyncSession, workspace_id: UUID) -> int:
    total = await session.scalar(
        select(func.count()).select_from(Scenario).where(Scenario.workspace_id == workspace_id)
    )
    return int(total or 0)


def scenario_ids_stmt(workspace_id: UUID):
    """Порядок библиотеки: приоритет оператора, затем время создания."""
    return (
        select(Scenario.id)
        .where(Scenario.workspace_id == workspace_id)
        .order_by(Scenario.priority.desc(), Scenario.created_at.asc(), Scenario.id.asc())
    )


async def list_scenario_ids(session: AsyncSession, workspace_id: UUID) -> list[UUID]:
    result = await session.scalars(scenario_ids_stmt(workspace_id))
    return list(result.all())


async def set_read_only(
    session: AsyncSession,
    *,
    workspace_id: UUID,
    scenario_ids: list[UUID],
    is_read_only: bool,
) -> None:
    """Меняет флаг только у сценариев, где он отличается, — лишних записей не делает."""
    if not scenario_ids:
        return
    await session.execute(
        update(Scenario)
        .where(
            Scenario.workspace_id == workspace_id,
            Scenario.id.in_(scenario_ids),
            Scenario.is_read_only.is_(not is_read_only),
        )
        .values(is_read_only=is_read_only)
        .execution_options(synchronize_session="fetch")
    )


async def delete_scenario(session: AsyncSession, scenario: Scenario) -> None:
    await session.delete(scenario)
    await session.flush()


def versions_stmt(scenario_id: UUID):
    return (
        select(ScenarioVersion)
        .where(ScenarioVersion.scenario_id == scenario_id)
        .order_by(ScenarioVersion.version_number.desc())
    )


async def get_version(
    session: AsyncSession, *, scenario_id: UUID, version_number: int
) -> ScenarioVersion | None:
    return await session.scalar(
        select(ScenarioVersion).where(
            ScenarioVersion.scenario_id == scenario_id,
            ScenarioVersion.version_number == version_number,
        )
    )


async def next_version_number(session: AsyncSession, scenario_id: UUID) -> int:
    current = await session.scalar(
        select(func.max(ScenarioVersion.version_number)).where(
            ScenarioVersion.scenario_id == scenario_id
        )
    )
    return int(current or 0) + 1


async def create_version(session: AsyncSession, **fields) -> ScenarioVersion:
    version = ScenarioVersion(**fields)
    session.add(version)
    await session.flush()
    return version


async def get_activation(
    session: AsyncSession, *, assistant_id: UUID, scenario_id: UUID
) -> ScenarioActivation | None:
    return await session.scalar(
        select(ScenarioActivation).where(
            ScenarioActivation.assistant_id == assistant_id,
            ScenarioActivation.scenario_id == scenario_id,
        )
    )


async def list_activations(
    session: AsyncSession,
    *,
    workspace_id: UUID,
    assistant_id: UUID,
    params: PageParams | None = None,
) -> list[tuple[ScenarioActivation, Scenario]]:
    stmt = (
        select(ScenarioActivation, Scenario)
        .join(Scenario, Scenario.id == ScenarioActivation.scenario_id)
        .where(
            ScenarioActivation.workspace_id == workspace_id,
            ScenarioActivation.assistant_id == assistant_id,
        )
        .order_by(ScenarioActivation.position.asc(), ScenarioActivation.created_at.asc())
    )
    if params is not None:
        stmt = stmt.offset(params.offset).limit(params.page_size)
    rows = await session.execute(stmt)
    return [(activation, scenario) for activation, scenario in rows.all()]


async def next_activation_position(session: AsyncSession, assistant_id: UUID) -> int:
    current = await session.scalar(
        select(func.max(ScenarioActivation.position)).where(
            ScenarioActivation.assistant_id == assistant_id
        )
    )
    return 0 if current is None else int(current) + 1


async def create_activation(session: AsyncSession, **fields) -> ScenarioActivation:
    activation = ScenarioActivation(**fields)
    session.add(activation)
    await session.flush()
    return activation


def active_scenarios_stmt(workspace_id: UUID, assistant_id: UUID):
    """Опубликованные и включённые у ассистента сценарии с их активной версией."""
    return (
        select(ScenarioActivation, Scenario, ScenarioVersion)
        .join(Scenario, Scenario.id == ScenarioActivation.scenario_id)
        .join(
            ScenarioVersion,
            and_(
                ScenarioVersion.scenario_id == Scenario.id,
                ScenarioVersion.version_number == Scenario.current_version,
            ),
        )
        .where(
            ScenarioActivation.workspace_id == workspace_id,
            ScenarioActivation.assistant_id == assistant_id,
            ScenarioActivation.is_enabled.is_(True),
            Scenario.status == ScenarioStatus.PUBLISHED,
        )
        .order_by(ScenarioActivation.position.asc(), ScenarioActivation.created_at.asc())
    )


async def list_active_scenarios(
    session: AsyncSession, *, workspace_id: UUID, assistant_id: UUID
) -> list[tuple[ScenarioActivation, Scenario, ScenarioVersion]]:
    rows = await session.execute(active_scenarios_stmt(workspace_id, assistant_id))
    return [(activation, scenario, version) for activation, scenario, version in rows.all()]


async def count_generations_since(
    session: AsyncSession, *, workspace_id: UUID, since: datetime
) -> int:
    total = await session.scalar(
        select(func.count())
        .select_from(ScenarioGeneration)
        .where(
            ScenarioGeneration.workspace_id == workspace_id,
            ScenarioGeneration.created_at >= since,
        )
    )
    return int(total or 0)


async def create_generation(session: AsyncSession, **fields) -> ScenarioGeneration:
    record = ScenarioGeneration(**fields)
    session.add(record)
    await session.flush()
    return record


async def create_intent_log(session: AsyncSession, **fields) -> IntentLog:
    entry = IntentLog(**fields)
    session.add(entry)
    await session.flush()
    return entry


async def save_dialog_snapshot(
    session: AsyncSession,
    *,
    workspace_id: UUID,
    assistant_id: UUID,
    scenario_id: UUID | None,
    channel: Channel,
    external_user_id: str,
    chat_id: int | None,
    current_node_id: str | None,
    collected_fields: dict[str, str],
    expires_at: datetime | None,
) -> ScenarioDialogState:
    """Заявка из сценария: собранные поля сохраняются в снимке состояния диалога."""
    state = await session.scalar(
        select(ScenarioDialogState).where(
            ScenarioDialogState.assistant_id == assistant_id,
            ScenarioDialogState.channel == channel,
            ScenarioDialogState.external_user_id == external_user_id,
        )
    )
    if state is None:
        state = ScenarioDialogState(
            workspace_id=workspace_id,
            assistant_id=assistant_id,
            scenario_id=scenario_id,
            channel=channel,
            external_user_id=external_user_id,
            chat_id=chat_id,
            current_node_id=current_node_id,
            awaiting_input=False,
            collected_fields=dict(collected_fields),
            expires_at=expires_at,
        )
        session.add(state)
    else:
        state.scenario_id = scenario_id
        state.chat_id = chat_id
        state.current_node_id = current_node_id
        state.awaiting_input = False
        state.collected_fields = dict(collected_fields)
        state.expires_at = expires_at
    await session.flush()
    return state
