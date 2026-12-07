"""Маршрутизация сообщений по сценариям и исполнение диалога в Telegram.

Порядок обработки: активный диалог сценария → триггерные фразы сценариев →
классификатор интентов → Fallback-нода ассистента → (при отсутствии сценария) база
знаний. Совпадение триггера запускает сценарий без вызова LLM. Ошибка классификатора
не мешает диалогу: возвращаем `False`, и пайплайн отвечает по базе знаний. Пустая
библиотека или отсутствие активаций тоже дают `False` — поведение бота не меняется.
"""

import logging
from dataclasses import dataclass
from datetime import timedelta
from uuid import UUID

from pydantic import ValidationError
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import AppError, TelegramError
from app.modules.assistants.models import Assistant
from app.modules.chat import repository as chat_repository
from app.modules.chat.escalation import notify_admins
from app.modules.engagement.models import BotUser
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
from app.modules.scenarios.state import DialogKey, RedisDialogStateStore
from app.modules.scenarios.triggers import TriggerMatch, match_triggers
from app.modules.telegram.client import TelegramClient
from app.modules.workspaces.models import Workspace
from app.shared.cache import Cache
from app.shared.enums import MessageRole
from app.shared.llm.deps import ChatClientFactory
from app.shared.llm.resolver import resolve_llm_credentials
from app.shared.time import utcnow

logger = logging.getLogger(__name__)

CALLBACK_PREFIX = "scn"
CALLBACK_DATA_LIMIT = 64


@dataclass
class ScenarioDeps:
    """Всё внешнее для исполнения сценария в одном сообщении."""

    session: AsyncSession
    assistant: Assistant
    workspace: Workspace
    bot_user: BotUser
    chat_id: int
    client: TelegramClient
    cache: Cache
    chat_factory: ChatClientFactory
    settings: Settings


async def handle_scenario_message(deps: ScenarioDeps, text: str) -> bool:
    """Обрабатывает сообщение сценарием; `False` — дальше работает база знаний."""
    candidates = await _load_candidates(deps.session, deps.assistant)
    if not candidates:
        return False

    store = RedisDialogStateStore(deps.cache)
    engine = ScenarioEngine(store)
    key = DialogKey(assistant_id=deps.assistant.id, chat_id=deps.chat_id)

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
                intent_matcher=_edge_matcher(deps),
            )
            if result.outputs or result.collected or result.handoff:
                await _log_intent(
                    deps,
                    scenario_id=state.scenario_id,
                    intent="input",
                    confidence=1.0,
                )
                await _finish_turn(deps, result, scenario_id=state.scenario_id, text=text)
                return True
            # Тупик в ветке: сообщение маршрутизируем заново, ниже — база знаний.

    triggered = _trigger_decision(candidates, text)
    if triggered is not None:
        selected, match = triggered
        result = await engine.start(selected.graph, scenario_id=selected.scenario_id, key=key)
        await _log_intent(
            deps,
            scenario_id=selected.scenario_id,
            intent=f"trigger:{match.phrase}",
            confidence=match.weight,
        )
        await _finish_turn(deps, result, scenario_id=selected.scenario_id, text=text)
        return True

    decision = await _classify(deps, candidates, text)
    if decision is None:
        return False
    if decision.selected is not None:
        selected = decision.selected
        result = await engine.start(selected.graph, scenario_id=selected.scenario_id, key=key)
        await _log_intent(
            deps,
            scenario_id=selected.scenario_id,
            intent=selected.name,
            confidence=decision.confidence,
        )
        await _finish_turn(deps, result, scenario_id=selected.scenario_id, text=text)
        return True

    fallback_id = await _run_fallback(deps, engine, candidates, key, text)
    if fallback_id is not None:
        await _log_intent(
            deps,
            scenario_id=fallback_id,
            intent="fallback",
            confidence=decision.confidence,
        )
        return True

    await _log_intent(deps, scenario_id=None, intent="none", confidence=decision.confidence)
    return False


async def handle_scenario_callback(deps: ScenarioDeps, data: str) -> bool:
    """Нажатие кнопки сценария: `scn:<button_id>` в callback_data inline-клавиатуры."""
    if not data.startswith(f"{CALLBACK_PREFIX}:"):
        return False
    button_id = data[len(CALLBACK_PREFIX) + 1 :]
    if not button_id:
        return False

    candidates = await _load_candidates(deps.session, deps.assistant)
    if not candidates:
        return False

    store = RedisDialogStateStore(deps.cache)
    engine = ScenarioEngine(store)
    key = DialogKey(assistant_id=deps.assistant.id, chat_id=deps.chat_id)
    state = await store.load(key)
    if state is None:
        return False
    graph = _graph_for(candidates, state.scenario_id)
    if graph is None:
        await store.clear(key)
        return False

    result = await engine.advance(graph, state=state, key=key, button_id=button_id)
    if not (result.outputs or result.collected or result.handoff):
        return False
    await _log_intent(
        deps,
        scenario_id=state.scenario_id,
        intent=f"button:{button_id}"[:255],
        confidence=1.0,
    )
    await _finish_turn(deps, result, scenario_id=state.scenario_id, text=f"кнопка {button_id}")
    return True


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
    deps: ScenarioDeps, candidates: list[ScenarioCandidate], text: str
) -> RoutingDecision | None:
    try:
        credentials = resolve_llm_credentials(deps.workspace, deps.settings)
    except AppError:
        logger.warning(
            "Сценарии ассистента %s: LLM недоступен, отвечаем по базе знаний",
            deps.assistant.id,
        )
        return None
    classifier = IntentClassifier(
        chat=deps.chat_factory(credentials),
        model=credentials.tagging_model,
        cache=deps.cache,
        settings=deps.settings,
    )
    decision = await classifier.classify(text, candidates, assistant_id=deps.assistant.id)
    if decision.degraded:
        await _log_intent(deps, scenario_id=None, intent="unavailable", confidence=0.0)
        return None
    return decision


def _edge_matcher(deps: ScenarioDeps) -> SemanticEdgeMatcher | None:
    """Выбор ветки по смыслу; без ключа LLM остаётся только кнопка."""
    try:
        credentials = resolve_llm_credentials(deps.workspace, deps.settings)
    except AppError:
        return None
    return SemanticEdgeMatcher(
        chat=deps.chat_factory(credentials),
        model=credentials.tagging_model,
        settings=deps.settings,
    )


async def _run_fallback(
    deps: ScenarioDeps,
    engine: ScenarioEngine,
    candidates: list[ScenarioCandidate],
    key: DialogKey,
    text: str,
) -> UUID | None:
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
        await _finish_turn(deps, result, scenario_id=candidate.scenario_id, text=text)
        return candidate.scenario_id
    return None


async def _finish_turn(
    deps: ScenarioDeps, result: EngineResult, *, scenario_id: UUID, text: str
) -> None:
    if result.collected:
        await _save_lead(deps, scenario_id, result)
    if result.handoff:
        await notify_admins(
            client=deps.client,
            assistant=deps.assistant,
            bot_user=deps.bot_user,
            question=text,
            reason="scenario_handoff",
            cache=deps.cache,
            settings=deps.settings,
        )
    await _deliver(deps, result)


async def _deliver(deps: ScenarioDeps, result: EngineResult) -> None:
    awaiting_node = None
    if result.state is not None and result.state.awaiting_input:
        awaiting_node = result.state.node_id
    for output in result.outputs:
        markup = _buttons_markup(output) if output.node_id == awaiting_node else None
        try:
            await deps.client.send_message(deps.chat_id, output.text, reply_markup=markup)
        except TelegramError:
            logger.warning(
                "Сценарий ассистента %s: Telegram не доставил ответ",
                deps.assistant.id,
            )
        await _save_assistant_message(deps, output.text)


def _buttons_markup(output: NodeOutput) -> dict | None:
    """Inline-кнопки с callback_data; слишком длинные id уходят в reply-клавиатуру."""
    if not output.buttons:
        return None
    inline = [
        [{"text": label, "callback_data": f"{CALLBACK_PREFIX}:{button_id}"}]
        for button_id, label in output.buttons
    ]
    if all(len(row[0]["callback_data"]) <= CALLBACK_DATA_LIMIT for row in inline):
        return {"inline_keyboard": inline}
    return {
        "keyboard": [[{"text": label} for _, label in output.buttons]],
        "resize_keyboard": True,
        "one_time_keyboard": True,
    }


async def _save_assistant_message(deps: ScenarioDeps, text: str) -> None:
    conversation = await chat_repository.get_or_create_conversation(
        deps.session, assistant_id=deps.assistant.id, bot_user_id=deps.bot_user.id
    )
    await chat_repository.create_message(
        deps.session,
        conversation_id=conversation.id,
        role=MessageRole.ASSISTANT,
        content=text,
    )
    await deps.session.commit()


async def _save_lead(deps: ScenarioDeps, scenario_id: UUID, result: EngineResult) -> None:
    """Заявка сохраняется в снимке состояния, администраторы получают уведомление."""
    await repository.save_dialog_snapshot(
        deps.session,
        workspace_id=deps.assistant.workspace_id,
        assistant_id=deps.assistant.id,
        scenario_id=scenario_id,
        chat_id=deps.chat_id,
        current_node_id=result.state.node_id if result.state else None,
        collected_fields=result.collected_fields,
        expires_at=utcnow() + timedelta(minutes=AWAIT_INPUT_TTL_MINUTES),
    )
    await deps.session.commit()
    summary = "; ".join(f"{key}: {value}" for key, value in result.collected.items())
    await notify_admins(
        client=deps.client,
        assistant=deps.assistant,
        bot_user=deps.bot_user,
        question=summary,
        reason="scenario_lead",
        cache=deps.cache,
        settings=deps.settings,
    )


async def _log_intent(
    deps: ScenarioDeps,
    *,
    scenario_id: UUID | None,
    intent: str,
    confidence: float,
) -> None:
    """Журнал маршрутизации: без ключей, только интент, уверенность и сценарий."""
    try:
        await repository.create_intent_log(
            deps.session,
            workspace_id=deps.assistant.workspace_id,
            assistant_id=deps.assistant.id,
            scenario_id=scenario_id,
            chat_id=deps.chat_id,
            intent=intent[:255],
            confidence=confidence,
        )
        await deps.session.commit()
    except SQLAlchemyError:
        await deps.session.rollback()
        logger.warning("Не удалось записать intent_log ассистента %s", deps.assistant.id)


def _graph_for(candidates: list[ScenarioCandidate], scenario_id: UUID) -> ScenarioGraph | None:
    return next(
        (candidate.graph for candidate in candidates if candidate.scenario_id == scenario_id),
        None,
    )
