"""Маршрутизация сообщений по сценариям: канало-независимое исполнение диалога.

Порядок обработки: активный диалог сценария → триггерные фразы сценариев →
классификатор интентов → Fallback-нода ассистента → (при отсутствии сценария) база
знаний. Совпадение триггера запускает сценарий без вызова LLM. Ошибка классификатора
не мешает диалогу: возвращаем `None`, и пайплайн отвечает по базе знаний. Пустая
библиотека или отсутствие активаций тоже дают `None` — поведение бота не меняется.

Транспорт здесь не участвует: результат возвращается как `ScenarioTurn` с текстами
нод, кнопками и действиями, а доставку в канал (Telegram, API) делает адаптер.
"""

import logging
from dataclasses import dataclass, field
from datetime import timedelta
from uuid import UUID

from pydantic import ValidationError
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import AppError
from app.core.modules import runtime as module_runtime
from app.modules.assistants.models import Assistant
from app.modules.leads.actions.create_lead_action import (
    CreateLeadAction,
    LeadCommand,
    lead_fields_from_collected,
)
from app.modules.leads.models import Lead
from app.modules.scenarios import repository
from app.modules.scenarios.classifier import (
    IntentClassifier,
    IntentMatch,
    RoutingDecision,
    ScenarioCandidate,
    SemanticEdgeMatcher,
    select_scenario,
)
from app.modules.scenarios.engine import EngineResult, NodeOutput, ScenarioEngine
from app.modules.scenarios.schemas import AWAIT_INPUT_TTL_MINUTES, ScenarioGraph, parse_graph
from app.modules.scenarios.state import DialogKey, DialogStateStore, RedisDialogStateStore
from app.modules.scenarios.triggers import TriggerMatch, match_triggers
from app.modules.telegram.deps import TelegramClientFactory
from app.modules.workspaces.models import Workspace
from app.shared.cache import Cache
from app.shared.enums import Channel, LeadDeliveryStatus, LeadSource
from app.shared.llm.deps import ChatClientFactory
from app.shared.llm.resolver import resolve_llm_credentials
from app.shared.time import utcnow

logger = logging.getLogger(__name__)

CALLBACK_PREFIX = "scn"


@dataclass
class ScenarioContext:
    """Всё внешнее для исполнения сценария в одном сообщении любого канала."""

    session: AsyncSession
    assistant: Assistant
    workspace: Workspace
    channel: Channel
    external_user_id: str
    cache: Cache
    chat_factory: ChatClientFactory
    settings: Settings
    # Чат Telegram для журналов; у не-Telegram каналов его нет.
    chat_id: int | None = None
    # Клиент бота для карточки заявки администраторам; в тестах подменяется.
    telegram_factory: TelegramClientFactory | None = None

    @property
    def dialog_key(self) -> DialogKey:
        return DialogKey(
            assistant_id=self.assistant.id,
            channel=self.channel,
            external_user_id=self.external_user_id,
        )


@dataclass
class ScenarioTurn:
    """Ответ сценария на сообщение или нажатие кнопки: что показать и куда идти дальше."""

    scenario_id: UUID
    question: str
    outputs: list[NodeOutput] = field(default_factory=list)
    awaiting_node_id: str | None = None
    handoff: bool = False
    collected: dict[str, str] = field(default_factory=dict)
    lead_id: UUID | None = None
    lead_delivery_status: LeadDeliveryStatus | None = None


async def handle_scenario_message(ctx: ScenarioContext, text: str) -> ScenarioTurn | None:
    """Обрабатывает сообщение сценарием; `None` — дальше работает база знаний."""
    candidates = await _load_candidates(ctx.session, ctx.assistant)
    if not candidates:
        return None

    store = RedisDialogStateStore(ctx.cache)
    engine = await _engine(ctx, store)
    key = ctx.dialog_key

    state = await store.load(key)
    if state is not None:
        graph = _graph_for(candidates, state.scenario_id)
        if graph is None:
            await store.clear(key)
        else:
            result = await engine.advance(
                graph,
                state=state,
                key=key,
                text=text,
                intent_matcher=_edge_matcher(ctx),
            )
            if result.outputs or result.collected or result.handoff:
                await _log_intent(
                    ctx,
                    scenario_id=state.scenario_id,
                    intent="input",
                    confidence=1.0,
                )
                return await _finish_turn(ctx, result, scenario_id=state.scenario_id, text=text)
            # Тупик в ветке: сообщение маршрутизируем заново, ниже — база знаний.

    triggered = _trigger_decision(candidates, text)
    if triggered is not None:
        selected, match = triggered
        result = await engine.start(selected.graph, scenario_id=selected.scenario_id, key=key)
        await _log_intent(
            ctx,
            scenario_id=selected.scenario_id,
            intent=f"trigger:{match.phrase}",
            confidence=match.weight,
        )
        return await _finish_turn(ctx, result, scenario_id=selected.scenario_id, text=text)

    decision = await _classify(ctx, candidates, text)
    if decision is None:
        return None
    if decision.selected is not None:
        selected = decision.selected
        result = await engine.start(selected.graph, scenario_id=selected.scenario_id, key=key)
        await _log_intent(
            ctx,
            scenario_id=selected.scenario_id,
            intent=selected.name,
            confidence=decision.confidence,
        )
        return await _finish_turn(ctx, result, scenario_id=selected.scenario_id, text=text)

    fallback = await _run_fallback(ctx, engine, candidates, key, text)
    if fallback is not None:
        scenario_id, result = fallback
        await _log_intent(
            ctx,
            scenario_id=scenario_id,
            intent="fallback",
            confidence=decision.confidence,
        )
        return await _finish_turn(ctx, result, scenario_id=scenario_id, text=text)

    await _log_intent(ctx, scenario_id=None, intent="none", confidence=decision.confidence)
    return None


async def handle_scenario_callback(ctx: ScenarioContext, data: str) -> ScenarioTurn | None:
    """Нажатие кнопки сценария: `scn:<button_id>` в данных кнопки канала."""
    if not data.startswith(f"{CALLBACK_PREFIX}:"):
        return None
    button_id = data[len(CALLBACK_PREFIX) + 1 :]
    if not button_id:
        return None

    candidates = await _load_candidates(ctx.session, ctx.assistant)
    if not candidates:
        return None

    store = RedisDialogStateStore(ctx.cache)
    engine = await _engine(ctx, store)
    key = ctx.dialog_key
    state = await store.load(key)
    if state is None:
        return None
    graph = _graph_for(candidates, state.scenario_id)
    if graph is None:
        await store.clear(key)
        return None

    result = await engine.advance(graph, state=state, key=key, button_id=button_id)
    if not (result.outputs or result.collected or result.handoff):
        return None
    await _log_intent(
        ctx,
        scenario_id=state.scenario_id,
        intent=f"button:{button_id}"[:255],
        confidence=1.0,
    )
    return await _finish_turn(
        ctx, result, scenario_id=state.scenario_id, text=f"кнопка {button_id}"
    )


async def _engine(ctx: ScenarioContext, store: DialogStateStore) -> ScenarioEngine:
    """Движок с хуками нод модулей, включённых у ассистента."""
    executors = await module_runtime.scenario_node_executors(ctx.session, ctx.assistant)
    return ScenarioEngine(store, node_executors=executors, node_context=ctx)


async def _load_candidates(session: AsyncSession, assistant: Assistant) -> list[ScenarioCandidate]:
    rows = await repository.list_active_scenarios(
        session, workspace_id=assistant.workspace_id, assistant_id=assistant.id
    )
    candidates: list[ScenarioCandidate] = []
    for activation, scenario, version in rows:
        try:
            graph = parse_graph(version.graph)
        except (AppError, ValidationError):
            logger.warning("Сценарий %s: активная версия не читается", scenario.id)
            continue
        if graph is None:
            continue
        candidates.append(
            ScenarioCandidate(
                scenario_id=scenario.id,
                name=scenario.name,
                position=activation.position,
                triggers=tuple(scenario.triggers or ()),
                graph=graph,
            )
        )
    return candidates


def _trigger_decision(
    candidates: list[ScenarioCandidate], text: str
) -> tuple[ScenarioCandidate, TriggerMatch] | None:
    """Сценарий по триггерной фразе: приоритет активации решает, вес — tie-breaker."""
    matches = match_triggers(text, candidates)
    if not matches:
        return None
    selected = select_scenario(
        candidates,
        tuple(
            IntentMatch(scenario_id=match.scenario_id, confidence=match.weight) for match in matches
        ),
    )
    if selected is None:
        return None
    match = next(item for item in matches if item.scenario_id == selected.scenario_id)
    return selected, match


async def _classify(
    ctx: ScenarioContext, candidates: list[ScenarioCandidate], text: str
) -> RoutingDecision | None:
    try:
        credentials = resolve_llm_credentials(ctx.workspace, ctx.settings)
    except AppError:
        logger.warning(
            "Сценарии ассистента %s: LLM недоступен, отвечаем по базе знаний",
            ctx.assistant.id,
        )
        return None
    classifier = IntentClassifier(
        chat=ctx.chat_factory(credentials),
        model=credentials.tagging_model,
        cache=ctx.cache,
        settings=ctx.settings,
    )
    decision = await classifier.classify(text, candidates, assistant_id=ctx.assistant.id)
    if decision.degraded:
        await _log_intent(ctx, scenario_id=None, intent="unavailable", confidence=0.0)
        return None
    return decision


def _edge_matcher(ctx: ScenarioContext) -> SemanticEdgeMatcher | None:
    """Выбор ветки по смыслу; без ключа LLM остаётся только кнопка."""
    try:
        credentials = resolve_llm_credentials(ctx.workspace, ctx.settings)
    except AppError:
        return None
    return SemanticEdgeMatcher(
        chat=ctx.chat_factory(credentials),
        model=credentials.tagging_model,
        settings=ctx.settings,
    )


async def _run_fallback(
    ctx: ScenarioContext,
    engine: ScenarioEngine,
    candidates: list[ScenarioCandidate],
    key: DialogKey,
    text: str,
) -> tuple[UUID, EngineResult] | None:
    """Fallback-нода первого по приоритету сценария, где она задана."""
    for candidate in candidates:
        fallback_node_id = candidate.graph.meta.fallback_node_id
        if fallback_node_id is None:
            continue
        result = await engine.start(
            candidate.graph,
            scenario_id=candidate.scenario_id,
            key=key,
            node_id=fallback_node_id,
        )
        if not result.outputs:
            continue
        return candidate.scenario_id, result
    return None


async def _finish_turn(
    ctx: ScenarioContext, result: EngineResult, *, scenario_id: UUID, text: str
) -> ScenarioTurn:
    lead: Lead | None = None
    if result.collected:
        lead = await _save_lead(ctx, scenario_id, result)
    awaiting_node_id = None
    if result.state is not None and result.state.awaiting_input:
        awaiting_node_id = result.state.node_id
    return ScenarioTurn(
        scenario_id=scenario_id,
        question=text,
        outputs=list(result.outputs),
        awaiting_node_id=awaiting_node_id,
        handoff=result.handoff,
        collected=dict(result.collected),
        lead_id=lead.id if lead is not None else None,
        lead_delivery_status=lead.delivery_status if lead is not None else None,
    )


async def _save_lead(ctx: ScenarioContext, scenario_id: UUID, result: EngineResult) -> Lead:
    """Заявка: снимок диалога канала и ядровая строка `leads` с карточкой админам."""
    await repository.save_dialog_snapshot(
        ctx.session,
        workspace_id=ctx.assistant.workspace_id,
        assistant_id=ctx.assistant.id,
        scenario_id=scenario_id,
        channel=ctx.channel,
        external_user_id=ctx.external_user_id,
        chat_id=ctx.chat_id,
        current_node_id=result.state.node_id if result.state else None,
        collected_fields=result.collected_fields,
        expires_at=utcnow() + timedelta(minutes=AWAIT_INPUT_TTL_MINUTES),
    )
    await ctx.session.commit()
    fields = lead_fields_from_collected(result.collected_fields)
    outcome = await CreateLeadAction(ctx.session, factory=ctx.telegram_factory).handle(
        assistant=ctx.assistant,
        command=LeadCommand(
            source=LeadSource.SCENARIO,
            channel=ctx.channel,
            external_user_id=ctx.external_user_id,
            client_name=fields.client_name,
            contact=fields.contact,
            service=fields.service,
            preferred_time=fields.preferred_time,
            comment=fields.comment,
            details=fields.details,
        ),
    )
    return outcome.lead


async def _log_intent(
    ctx: ScenarioContext,
    *,
    scenario_id: UUID | None,
    intent: str,
    confidence: float,
) -> None:
    """Журнал маршрутизации: без ключей, только интент, уверенность и сценарий."""
    try:
        await repository.create_intent_log(
            ctx.session,
            workspace_id=ctx.assistant.workspace_id,
            assistant_id=ctx.assistant.id,
            scenario_id=scenario_id,
            chat_id=ctx.chat_id,
            channel=ctx.channel,
            external_user_id=ctx.external_user_id,
            intent=intent[:255],
            confidence=confidence,
        )
        await ctx.session.commit()
    except SQLAlchemyError:
        await ctx.session.rollback()
        logger.warning("Не удалось записать intent_log ассистента %s", ctx.assistant.id)


def _graph_for(candidates: list[ScenarioCandidate], scenario_id: UUID) -> ScenarioGraph | None:
    return next(
        (candidate.graph for candidate in candidates if candidate.scenario_id == scenario_id),
        None,
    )
