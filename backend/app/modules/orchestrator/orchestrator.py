"""Общий оркестратор ответа: сценарии → RAG, единый биллинг и журнал для всех каналов."""

import logging
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, replace
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import AppError, InsufficientFundsError
from app.modules.assistants.models import Assistant
from app.modules.billing import service as billing
from app.modules.chat import repository as chat_repository
from app.modules.chat.models import RequestLog
from app.modules.chat.pipeline import ChatAnswer, ChatPipeline
from app.modules.orchestrator.dto import (
    AssistantReply,
    ReplyButton,
    ReplyPart,
    build_reply_dto,
)
from app.modules.scenarios import runtime as scenario_runtime
from app.modules.telegram.deps import TelegramClientFactory
from app.modules.workspaces.models import Workspace
from app.shared.cache import Cache
from app.shared.enums import Channel, MessageRole, RequestStatus
from app.shared.llm.deps import ChatClientFactory, EmbedderFactory
from app.shared.rag_search.base import ExternalKnowledgeClient
from app.shared.vector.base import VectorStore

logger = logging.getLogger(__name__)


@dataclass
class OrchestratorDeps:
    """Всё внешнее для одного хода ассистента в конкретном канале."""

    session: AsyncSession
    assistant: Assistant
    workspace: Workspace
    channel: Channel
    external_user_id: str
    cache: Cache
    chat_factory: ChatClientFactory
    embedder_factory: EmbedderFactory
    vector_store: VectorStore
    settings: Settings
    bot_user_id: UUID | None = None
    chat_id: int | None = None
    api_key_id: UUID | None = None
    # Клиент бота для карточек заявок и эскалации; в тестах подменяется.
    telegram_factory: TelegramClientFactory | None = None
    # Клиент внешней базы знаний rag-search; без него внешняя БЗ не используется.
    external_knowledge_client: ExternalKnowledgeClient | None = None


class AssistantOrchestrator:
    """Один пайплайн ответа для Telegram и публичного API."""

    def __init__(self, deps: OrchestratorDeps) -> None:
        self._deps = deps

    async def answer(
        self,
        message: str,
        *,
        request_log: RequestLog | None = None,
        on_thinking: Callable[[], Awaitable[None]] | None = None,
        forwarded: bool = False,
    ) -> AssistantReply:
        """Проверяет баланс, строит ответ и списывает цену только за успешный результат.

        `forwarded` — сообщение переслано: для модели это недоверенные данные.
        """
        deps = self._deps
        session = deps.session
        started = time.monotonic()
        quote: billing.PriceQuote | None = None
        log = request_log or await chat_repository.create_request_log(
            session,
            workspace_id=deps.workspace.id,
            assistant_id=deps.assistant.id,
            api_key_id=deps.api_key_id,
            channel=deps.channel,
            external_user_id=deps.external_user_id,
            question=message,
            status=RequestStatus.PENDING,
        )
        try:
            if deps.settings.billing_enforced:
                # Цена с учётом активной скидки считается до вызова LLM: баланса должно
                # хватать именно на неё, и списание потом не уйдёт в минус.
                quote = await billing.price_quote(session, deps.workspace)
                billing.ensure_funds(deps.workspace, quote.price_minor)
            conversation = await chat_repository.get_or_create_conversation(
                session,
                assistant_id=deps.assistant.id,
                channel=deps.channel,
                external_user_id=deps.external_user_id,
                bot_user_id=deps.bot_user_id,
            )
            history = await chat_repository.history_dicts(
                session, conversation.id, deps.settings.history_limit
            )
            await chat_repository.create_message(
                session,
                conversation_id=conversation.id,
                role=MessageRole.USER,
                content=message,
                channel=deps.channel,
                external_user_id=deps.external_user_id,
            )
            await session.commit()
            reply = await self._generate(
                message=message,
                history=history,
                conversation_id=conversation.id,
                on_thinking=on_thinking,
                forwarded=forwarded,
            )
            await save_reply_history(session, reply)
        except AppError as exc:
            await chat_repository.mark_request_failed(
                session, log, error_code=exc.code, error_message=exc.message, started=started
            )
            raise
        except Exception:
            # Любая неожиданная ошибка тоже закрывает журнал: задача не остаётся в работе.
            logger.exception(
                "Запрос %s: необработанная ошибка, журнал переводится в failed", log.id
            )
            # Текст исключения остаётся только в логе: он может содержать внутренности.
            await chat_repository.mark_request_failed(
                session,
                log,
                error_code="internal_error",
                error_message="Внутренняя ошибка",
                started=started,
            )
            raise

        charge = billing.Charge.free()
        if deps.settings.billing_enforced:
            try:
                charge = await billing.charge_request(
                    session, deps.workspace, request_log_id=log.id, quote=quote
                )
            except InsufficientFundsError as exc:
                # Баланс израсходовал параллельный запрос: журнал закрывается отказом.
                await chat_repository.mark_request_failed(
                    session, log, error_code=exc.code, error_message=exc.message, started=started
                )
                raise
            except Exception:
                # Списание стоит вне основного try: сбой между списанием и commit
                # не должен оставлять журнал в работе.
                logger.exception("Запрос %s: ошибка списания, журнал переводится в failed", log.id)
                # Текст исключения остаётся только в логе: он может содержать внутренности.
                await chat_repository.mark_request_failed(
                    session,
                    log,
                    error_code="internal_error",
                    error_message="Внутренняя ошибка",
                    started=started,
                )
                raise
        dto = build_reply_dto(reply)
        log.status = RequestStatus.SUCCEEDED
        log.answer = dto.text
        log.response_payload = dto.model_dump(mode="json")
        log.scenario_id = reply.scenario_id
        log.node_id = dto.node_id
        log.is_fallback = reply.fallback
        log.duration_ms = chat_repository.elapsed_ms(started)
        log.base_price_minor = charge.base_price_minor
        log.price_minor = charge.price_minor
        log.charged_minor = charge.charged_minor
        await session.commit()
        return replace(reply, request_log_id=log.id)

    async def _generate(
        self,
        *,
        message: str,
        history: list[dict[str, Any]],
        conversation_id: UUID,
        on_thinking: Callable[[], Awaitable[None]] | None,
        forwarded: bool = False,
    ) -> AssistantReply:
        deps = self._deps
        context = scenario_runtime.ScenarioContext(
            session=deps.session,
            assistant=deps.assistant,
            workspace=deps.workspace,
            channel=deps.channel,
            external_user_id=deps.external_user_id,
            chat_id=deps.chat_id,
            cache=deps.cache,
            chat_factory=deps.chat_factory,
            settings=deps.settings,
            telegram_factory=deps.telegram_factory,
        )
        channel, external_user_id = deps.channel, deps.external_user_id
        turn = await scenario_runtime.handle_scenario_message(context, message)
        if turn is not None:
            return reply_from_turn(
                turn,
                conversation_id,
                channel=channel,
                external_user_id=external_user_id,
            )

        if on_thinking is not None:
            await on_thinking()
        pipeline = ChatPipeline(
            settings=deps.settings,
            embedder_factory=deps.embedder_factory,
            chat_factory=deps.chat_factory,
            vector_store=deps.vector_store,
            session=deps.session,
            telegram_factory=deps.telegram_factory,
            external_knowledge_client=deps.external_knowledge_client,
        )
        result = await pipeline.answer(
            assistant=deps.assistant,
            workspace=deps.workspace,
            question=message,
            history=history,
            conversation_id=conversation_id,
            bot_user_id=deps.bot_user_id,
            external_user_id=deps.external_user_id,
            channel=deps.channel,
            forwarded=forwarded,
        )
        return _reply_from_chat(
            result, conversation_id, channel=channel, external_user_id=external_user_id
        )


def reply_from_turn(
    turn: scenario_runtime.ScenarioTurn,
    conversation_id: UUID,
    *,
    channel: Channel,
    external_user_id: str,
) -> AssistantReply:
    """Ответ сценария в общем виде: части, кнопки, ожидающая ввода нода и действия."""
    parts = tuple(
        ReplyPart(
            text=output.text,
            node_id=output.node_id,
            buttons=tuple(
                ReplyButton(id=button_id, label=label) for button_id, label in output.buttons
            ),
            direct_buttons=tuple(
                ReplyButton(id=data, label=label) for label, data in output.direct_buttons
            ),
            action=output.action,
        )
        for output in turn.outputs
    )
    return AssistantReply(
        conversation_id=conversation_id,
        channel=channel,
        external_user_id=external_user_id,
        parts=parts,
        scenario_id=turn.scenario_id,
        awaiting_node_id=turn.awaiting_node_id,
        handoff=turn.handoff,
        collected=dict(turn.collected),
        lead_id=turn.lead_id,
        lead_delivery_status=turn.lead_delivery_status,
    )


def _reply_from_chat(
    result: ChatAnswer,
    conversation_id: UUID,
    *,
    channel: Channel,
    external_user_id: str,
) -> AssistantReply:
    return AssistantReply(
        conversation_id=conversation_id,
        channel=channel,
        external_user_id=external_user_id,
        parts=(ReplyPart(text=result.answer),),
        sources=tuple(result.sources),
        fallback=result.fallback,
        escalated=result.escalated,
        escalation_reason=result.escalation_reason,
        lead_id=result.lead_id,
        lead_delivery_status=result.lead_delivery_status,
        tool_context=result.tool_context,
    )


async def save_reply_history(session: AsyncSession, reply: AssistantReply) -> None:
    """История общая для всех каналов: каждая часть хода сохраняется с меткой канала."""
    last_index = len(reply.parts) - 1
    for index, part in enumerate(reply.parts):
        is_last = index == last_index
        await chat_repository.create_message(
            session,
            conversation_id=reply.conversation_id,
            role=MessageRole.ASSISTANT,
            content=part.text,
            channel=reply.channel,
            external_user_id=reply.external_user_id,
            sources=(
                [
                    {
                        "filename": source.filename,
                        "page": source.page,
                        "score": source.score,
                        "origin": source.origin,
                    }
                    for source in reply.sources
                ]
                if is_last
                else None
            ),
            tool_context=(
                [dict(item) for item in reply.tool_context]
                if is_last and reply.tool_context
                else None
            ),
            is_fallback=reply.fallback if is_last else False,
            is_escalation=reply.escalated if is_last else False,
        )
    await session.commit()
