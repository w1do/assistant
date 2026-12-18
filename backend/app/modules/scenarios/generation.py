"""AI-генерация черновика сценария: промпт, ретраи, лимиты и сохранение черновика.

Модель вызывается до `1 + scenario_generation_retries` раз: невалидный ответ
дополняется уточняющим сообщением с перечнем ошибок. Если ни одна попытка не дала
сценарий по схеме v1, оператор получает 422 `scenario_generation_failed`, а черновик
не создаётся. Замечания валидатора графа не блокируют сохранение: они возвращаются
предупреждениями, а лимит генераций тратит только успешная генерация.
"""

import logging
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.errors import (
    ScenarioGenerationFailedError,
    ScenarioGenerationLimitReachedError,
    ScenarioLimitReachedError,
)
from app.modules.scenarios import repository
from app.modules.scenarios.json_tools import extract_json_object
from app.modules.scenarios.prompts import (
    TEMPLATES,
    build_generation_messages,
    build_retry_message,
)
from app.modules.scenarios.schemas import (
    ScenarioGeneratedDraft,
    ScenarioGenerateRequest,
    ScenarioGraph,
    ScenarioTemplateRead,
)
from app.modules.scenarios.service import scenario_read
from app.modules.scenarios.validation import validate_graph
from app.modules.users.models import User
from app.modules.workspaces.models import Workspace
from app.shared.enums import ScenarioStatus
from app.shared.llm.base import ChatModel
from app.shared.llm.deps import ChatClientFactory
from app.shared.llm.resolver import resolve_llm_credentials
from app.shared.time import utcnow
from app.shared.unit_of_work import UnitOfWork

logger = logging.getLogger(__name__)

DRAFT_NAME_LENGTH = 120


@dataclass(frozen=True)
class GeneratedDraft:
    graph: ScenarioGraph
    attempts: int


def _format_error(error: Mapping[str, Any]) -> str:
    location = ".".join(str(part) for part in error.get("loc", ())) or "граф"
    return f"{location}: {error.get('msg', 'ошибка схемы')}"


def _graph_from_answer(raw: str, *, max_nodes: int) -> tuple[ScenarioGraph | None, str]:
    """Разбирает ответ модели; `None` — ответ не годится, строка — причина для ретрая."""
    payload = extract_json_object(raw)
    if payload is None:
        return None, "ответ не является JSON-объектом"
    try:
        graph = ScenarioGraph.model_validate(payload)
    except ValidationError as exc:
        details = "; ".join(_format_error(error) for error in exc.errors()[:5])
        return None, f"схема v1 не пройдена ({details})"
    if not graph.nodes:
        return None, "в сценарии нет ни одной ноды"
    if len(graph.nodes) > max_nodes:
        return None, f"нод больше лимита ({len(graph.nodes)} > {max_nodes})"
    return graph, ""


def _draft_name(prompt: str) -> str:
    text = " ".join(prompt.split())
    return text[:DRAFT_NAME_LENGTH] or "AI-сценарий"


def _month_start(moment: datetime) -> datetime:
    return moment.replace(day=1, hour=0, minute=0, second=0, microsecond=0)


def list_templates() -> list[ScenarioTemplateRead]:
    """Каталог заготовок для UI: без вызова LLM."""
    return [
        ScenarioTemplateRead(
            id=template.id,
            title=template.title,
            description=template.description,
            prompt=template.prompt,
            graph=ScenarioGraph.model_validate(template.graph),
        )
        for template in TEMPLATES
    ]


class ScenarioDraftGenerator:
    """Просит LLM собрать сценарий и повторяет запрос с уточнением ошибок."""

    def __init__(self, *, chat: ChatModel, model: str, settings: Settings) -> None:
        self._chat = chat
        self._model = model
        self._settings = settings

    async def generate(self, prompt: str) -> GeneratedDraft:
        max_nodes = self._settings.scenario_nodes_limit
        messages = build_generation_messages(prompt, max_nodes=max_nodes)
        attempts = self._settings.scenario_generation_retries + 1
        last_errors = "ответ модели пуст"
        for attempt in range(1, attempts + 1):
            raw = await self._chat.chat(messages, model=self._model)
            graph, errors = _graph_from_answer(raw, max_nodes=max_nodes)
            if graph is not None:
                return GeneratedDraft(graph=graph, attempts=attempt)
            last_errors = errors
            logger.warning("AI-сценарий, попытка %s из %s: %s", attempt, attempts, errors)
            messages = [
                *messages,
                {"role": "assistant", "content": raw},
                {"role": "user", "content": build_retry_message(errors)},
            ]
        raise ScenarioGenerationFailedError(
            f"Модель не вернула сценарий по схеме за {attempts} попытки: {last_errors}",
            details={"attempts": attempts, "reason": last_errors},
        )


async def generate_scenario_draft(
    session: AsyncSession,
    *,
    workspace: Workspace,
    user: User,
    payload: ScenarioGenerateRequest,
    chat_factory: ChatClientFactory,
    settings: Settings | None = None,
) -> ScenarioGeneratedDraft:
    """Генерирует черновик и кладёт его в библиотеку проекта; публикации нет."""
    config = settings or get_settings()
    existing = await repository.count_scenarios(session, workspace.id)
    if existing >= config.scenario_limit:
        raise ScenarioLimitReachedError(
            f"В библиотеке уже {existing} сценариев, лимит тарифа — {config.scenario_limit}. "
            "Удалите лишние сценарии или смените тариф",
            details={"limit": config.scenario_limit, "current": existing},
        )
    used = await repository.count_generations_since(
        session, workspace_id=workspace.id, since=_month_start(utcnow())
    )
    if used >= config.scenario_generation_limit:
        raise ScenarioGenerationLimitReachedError(
            f"AI-генераций в этом месяце уже {used}, лимит тарифа — "
            f"{config.scenario_generation_limit}",
            details={"limit": config.scenario_generation_limit, "current": used},
        )

    credentials = resolve_llm_credentials(workspace, config)
    generator = ScenarioDraftGenerator(
        chat=chat_factory(credentials), model=credentials.chat_model, settings=config
    )
    draft = await generator.generate(payload.prompt)
    warnings = validate_graph(draft.graph)

    async with UnitOfWork(session):
        scenario = await repository.create_scenario(
            session,
            workspace_id=workspace.id,
            name=payload.name or _draft_name(payload.prompt),
            priority=0,
            status=ScenarioStatus.DRAFT,
            draft_graph=draft.graph.model_dump(mode="json"),
            created_by_id=user.id,
        )
        await repository.create_generation(
            session,
            workspace_id=workspace.id,
            scenario_id=scenario.id,
            created_by_id=user.id,
            prompt=payload.prompt,
        )
    return ScenarioGeneratedDraft(
        scenario=scenario_read(scenario),
        draft_graph=draft.graph,
        warnings=warnings,
        attempts=draft.attempts,
    )
