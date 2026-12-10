"""RAG-пайплайн: эмбеддинг вопроса → Qdrant → ответ LLM (строго/fallback/по промпту).

Модели разрешены ядровой инструмент `create_lead` (заявка сохраняется в ядровой таблице
`leads`, карточка уходит администраторам) и инструменты модулей, установленных на проект
и включённых у ассистента: их объявляет модуль через `registry.register_llm_tool`, ядро
передаёт вызов по имени функции и возвращает результат сообщением роли `tool`. Текст
модели, где заявка «передана» или запись обещана без вызова инструмента, вырезается
guard'ами. Два сбоя инструментов подряд — повод эскалировать администратору: клиент
получает честный текст по фактическому состоянию, а не обещание записи.

Строгий режим ассистента (`strict_mode`) закрывает код, безопасность, инъекции и
офтоп до вызова модели (`guard_in.py`), а ответ проверяется выход-гардом
(`guard_out.py`): одна регенерация с усиленной политикой, дальше шаблонный отказ.
"""

import asyncio
import json
import logging
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.modules import runtime as module_runtime
from app.core.modules.registry import (
    LLM_TOOL_CLIENT_REPLY_KEY,
    LLM_TOOL_COMMITTED_KEY,
    LLMToolHandler,
)
from app.modules.assistants.models import Assistant
from app.modules.chat import repository as chat_repository
from app.modules.chat.booking_guard import BookingFacts, check_booking_reply, honest_reply
from app.modules.chat.escalation import TOOL_FAILURE_REASON, requests_human
from app.modules.chat.guard_in import GuardVerdict, LLMOffTopicClassifier, check_inbound
from app.modules.chat.guard_in import snippet as inbound_snippet
from app.modules.chat.guard_out import check_outbound
from app.modules.chat.guard_out import snippet as outbound_snippet
from app.modules.chat.lead_guard import claims_lead_sent, has_substance, strip_lead_claims
from app.modules.chat.prompts import (
    FORWARDED_UNTRUSTED_PREFIX,
    HUMAN_TRANSFER_REPLY,
    LEAD_ASK_DETAILS_REPLY,
    LEAD_DELIVERED_REPLY,
    LEAD_NOT_DELIVERED_REPLY,
    build_system_prompt,
    guard_refusal,
)
from app.modules.leads.actions.create_lead_action import (
    CreateLeadAction,
    LeadCommand,
    lead_fields_from_arguments,
)
from app.modules.telegram.deps import TelegramClientFactory
from app.modules.workspaces.models import Workspace
from app.shared.enums import Channel, LeadDeliveryStatus, LeadSource
from app.shared.llm.base import ChatModel, ChatResult, Embedder, LLMMessage, ToolCall
from app.shared.llm.resolver import LLMCredentials, resolve_llm_credentials
from app.shared.vector.base import VectorStore

logger = logging.getLogger(__name__)

EmbedderFactory = Callable[[str], Embedder]
ChatClientFactory = Callable[[LLMCredentials], ChatModel]

NEUTRAL_EMPTY_ANSWER = "Не нашёл подходящего ответа — попробуйте переформулировать вопрос."

LEAD_TOOL_NAME = "create_lead"
# Сколько раз модель вызывается в одном ходе: вызов → результат → ответ, не больше трёх.
TOOL_MAX_STEPS = 3
# Сколько ждём обработчик инструмента модуля, прежде чем вернуть модели ошибку.
TOOL_TIMEOUT_SECONDS = 20.0
# Сбои подряд, после которых администратор получает карточку, а клиент — честный текст.
TOOL_FAILURES_BEFORE_ESCALATION = 2
# Коды отказа самого вызова: обработчик упал, не ответил вовремя или инструмент не объявлен.
TOOL_FAILURE_CODES = frozenset({"tool_failed", "tool_timeout", "unknown_tool"})

# Инструмент заявки: описание и поля — на русском, их читает модель.
LEAD_TOOL: dict[str, Any] = {
    "type": "function",
    "function": {
        "name": LEAD_TOOL_NAME,
        "description": (
            "Сохраняет заявку клиента и передаёт её администратору ассистента. Вызывай, "
            "когда клиент хочет оставить заявку, записаться или ждёт звонка. Нужны услуга "
            "(или суть обращения) и хотя бы один способ связи: контакт либо удобное время. "
            "Если этих данных нет — сначала уточни их у клиента."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "client_name": {
                    "type": "string",
                    "description": "Имя клиента, как он представился",
                },
                "contact": {
                    "type": "string",
                    "description": "Телефон, email или @username для ответа клиенту",
                },
                "service": {
                    "type": "string",
                    "description": "Услуга или суть обращения: что клиенту нужно",
                },
                "preferred_time": {
                    "type": "string",
                    "description": "Удобное клиенту время словами, как он его назвал",
                },
                "comment": {
                    "type": "string",
                    "description": "Прочие пожелания и подробности заявки",
                },
                "details": {
                    "type": "object",
                    "description": "Дополнительные поля заявки, если клиент их сообщил",
                    "additionalProperties": {"type": "string"},
                },
            },
            "required": ["service"],
        },
    },
}

DELIVERED_STATUSES = (LeadDeliveryStatus.DELIVERED, LeadDeliveryStatus.PARTIAL)


@dataclass(frozen=True)
class ChatSource:
    filename: str
    page: int | None
    score: float


@dataclass(frozen=True)
class ChatAnswer:
    answer: str
    sources: list[ChatSource]
    fallback: bool
    escalated: bool = False
    escalation_reason: str | None = None
    lead_id: UUID | None = None
    lead_delivery_status: LeadDeliveryStatus | None = None


@dataclass(frozen=True)
class ToolTurn:
    """Ход диалога с инструментами: последний ответ модели, заявка и их фактическое состояние."""

    result: ChatResult
    lead: ChatAnswer | None = None
    facts: BookingFacts = field(default_factory=BookingFacts)
    # Сбои инструментов подряд: после порога администратора уведомляет доставка.
    tool_failures: int = 0


class ChatPipeline:
    """Общий пайплайн для Telegram и тест-чата."""

    def __init__(
        self,
        *,
        settings: Settings,
        embedder_factory: EmbedderFactory,
        chat_factory: ChatClientFactory,
        vector_store: VectorStore,
        session: AsyncSession | None = None,
        telegram_factory: TelegramClientFactory | None = None,
        deliver_leads: bool = True,
    ) -> None:
        self._settings = settings
        self._embedder_factory = embedder_factory
        self._chat_factory = chat_factory
        self._vector_store = vector_store
        # Без сессии заявку сохранить некуда — инструмент модели не предлагается.
        self._session = session
        self._telegram_factory = telegram_factory
        self._deliver_leads = deliver_leads

    async def answer(
        self,
        *,
        assistant: Assistant,
        workspace: Workspace,
        question: str,
        history: list[dict[str, str]] | None = None,
        conversation_id: UUID | None = None,
        bot_user_id: UUID | None = None,
        external_user_id: str = "",
        channel: Channel = Channel.TELEGRAM,
        forwarded: bool = False,
    ) -> ChatAnswer:
        if requests_human(question):
            return ChatAnswer(
                answer=HUMAN_TRANSFER_REPLY,
                sources=[],
                fallback=False,
                escalated=True,
                escalation_reason="human_request",
            )

        topic = (assistant.topic_scope or "").strip() or workspace.name
        # Жёсткие категории проверяются без модели: отказ не ждёт и не тратит LLM.
        verdict = await check_inbound(assistant, question, topic=topic)
        if verdict.blocked:
            return await self._guard_inbound_answer(assistant, verdict, question)

        credentials = resolve_llm_credentials(workspace, self._settings)
        embedder = self._embedder_factory(credentials.api_key)
        chat = self._chat_factory(credentials)

        # Тематический скоуп: дешёвый классификатор — только за флагом настроек.
        if (
            assistant.strict_mode
            and assistant.topic_scope
            and self._settings.guard_offtopic_classifier
        ):
            classifier = LLMOffTopicClassifier(
                chat,
                credentials.chat_model,
                timeout=self._settings.guard_offtopic_timeout_seconds,
            )
            verdict = await check_inbound(assistant, question, topic=topic, classifier=classifier)
            if verdict.blocked:
                return await self._guard_inbound_answer(assistant, verdict, question)

        vector = (await embedder.embed_texts([question]))[0]

        results = await self._vector_store.search(
            workspace.id,
            assistant_id=assistant.id,
            vector=vector,
            limit=self._settings.rag_top_k,
        )
        sources = [
            ChatSource(
                filename=str(result.get("payload", {}).get("filename", "")),
                page=_optional_int(result.get("payload", {}).get("page")),
                score=round(float(result.get("score", 0.0)), 4),
            )
            for result in results
        ]
        relevant = [
            result
            for result in results
            if float(result.get("score", 0.0)) >= self._settings.score_threshold
        ]
        fallback = bool(results) and not relevant
        context_results = relevant or (results if fallback else [])

        lead_tool = self._session is not None
        # Подсказки модулей: ядро спрашивает реестр, имён модулей здесь нет.
        module_hints = (
            await module_runtime.prompt_hints(self._session, assistant)
            if self._session is not None
            else []
        )
        # Инструменты модулей: только установленные на проект и включённые у ассистента.
        module_tools = (
            await module_runtime.llm_tools(self._session, assistant)
            if self._session is not None
            else []
        )
        tools = ([LEAD_TOOL] if lead_tool else []) + [tool.spec for tool in module_tools]
        handlers = {tool.name: tool.handler for tool in module_tools}
        tool_context = (
            module_runtime.LLMToolContext(
                session=self._session,
                assistant=assistant,
                workspace=workspace,
                channel=channel,
                external_user_id=external_user_id,
                conversation_id=conversation_id,
                bot_user_id=bot_user_id,
            )
            if self._session is not None
            else None
        )
        system_prompt = build_system_prompt(
            assistant,
            context_chunks=[
                str(result.get("payload", {}).get("text", "")) for result in context_results
            ],
            fallback=fallback,
            lead_tool=lead_tool,
            topic=topic,
            module_hints=module_hints,
        )
        messages: list[LLMMessage] = [{"role": "system", "content": system_prompt}]
        for item in (history or [])[-self._settings.history_limit :]:
            if item.get("role") in {"user", "assistant"} and item.get("content"):
                messages.append({"role": item["role"], "content": str(item["content"])})
        user_content = f"{FORWARDED_UNTRUSTED_PREFIX}{question}" if forwarded else question
        messages.append({"role": "user", "content": user_content})

        turn = await self._run_tools(
            chat,
            messages,
            model=credentials.chat_model,
            tools=tools,
            handlers=handlers,
            context=tool_context,
            assistant=assistant,
            conversation_id=conversation_id,
            bot_user_id=bot_user_id,
            external_user_id=external_user_id,
            channel=channel,
        )
        result = turn.result
        if assistant.strict_mode and not result.tool_calls:
            result, refusal = await self._guard_outbound(
                assistant=assistant,
                chat=chat,
                messages=messages,
                result=result,
                model=credentials.chat_model,
                lead_tool=lead_tool,
                tools=tools,
                topic=topic,
                fallback=fallback,
                module_hints=module_hints,
                context_chunks=[
                    str(item.get("payload", {}).get("text", "")) for item in context_results
                ],
            )
            if refusal is not None:
                return ChatAnswer(answer=refusal, sources=[], fallback=fallback)
            # Регенерация могла снова позвать ядровой инструмент: заявка обрабатывается так же.
            lead_call = next(
                (call for call in result.tool_calls if call.name == LEAD_TOOL_NAME), None
            )
            if turn.lead is None and lead_call is not None:
                turn = ToolTurn(
                    result=result,
                    lead=await self._create_lead(
                        assistant=assistant,
                        arguments=lead_call.arguments,
                        conversation_id=conversation_id,
                        bot_user_id=bot_user_id,
                        external_user_id=external_user_id,
                        channel=channel,
                    ),
                    facts=turn.facts,
                )
        if turn.lead is not None:
            return replace(turn.lead, sources=sources, fallback=fallback)

        text = (result.content or "").strip() or NEUTRAL_EMPTY_ANSWER
        text = await self._guard_booking_reply(assistant, text, facts=turn.facts)
        answer = ChatAnswer(
            answer=self._guard_lead_claim(assistant, text), sources=sources, fallback=fallback
        )
        if turn.tool_failures < TOOL_FAILURES_BEFORE_ESCALATION:
            return answer
        # Инструменты отказали дважды подряд: текст модели клиенту не доверяем —
        # он получает честное состояние, а администратору уходит карточка доставки.
        return replace(
            answer,
            answer=honest_reply(turn.facts),
            escalated=True,
            escalation_reason=TOOL_FAILURE_REASON,
        )

    async def _run_tools(
        self,
        chat: ChatModel,
        messages: list[LLMMessage],
        *,
        model: str,
        tools: list[dict[str, Any]],
        handlers: dict[str, LLMToolHandler],
        context: module_runtime.LLMToolContext | None,
        assistant: Assistant,
        conversation_id: UUID | None,
        bot_user_id: UUID | None,
        external_user_id: str,
        channel: Channel,
    ) -> ToolTurn:
        """Цикл инструментов: вызов → результат роли `tool` → повторный ответ модели.

        `create_lead` остаётся ядровым и обрабатывается сразу: его ответ клиенту —
        шаблон по факту доставки. Инструменты модулей вызываются через реестр по имени
        функции, результат уходит модели сообщением роли `tool` с `tool_call_id`.
        """
        lead: ChatAnswer | None = None
        client_reply = ""
        tool_used = False
        committed = False
        failures = 0
        result = ChatResult()
        for step in range(TOOL_MAX_STEPS):
            result = await self._respond(chat, messages, model=model, tools=tools)
            if not result.tool_calls:
                break
            call_ids = [_call_id(call, step, index) for index, call in enumerate(result.tool_calls)]
            messages.append(_assistant_tool_message(result, call_ids))
            for call, call_id in zip(result.tool_calls, call_ids, strict=True):
                if call.name == LEAD_TOOL_NAME:
                    lead = await self._create_lead(
                        assistant=assistant,
                        arguments=call.arguments,
                        conversation_id=conversation_id,
                        bot_user_id=bot_user_id,
                        external_user_id=external_user_id,
                        channel=channel,
                    )
                    continue
                outcome = await self._call_module_tool(
                    assistant,
                    name=call.name,
                    handler=handlers.get(call.name),
                    arguments=call.arguments,
                    context=context,
                )
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": call_id,
                        "content": json.dumps(outcome, ensure_ascii=False, default=str),
                    }
                )
                failures = failures + 1 if _is_tool_failure(outcome) else 0
                if failures == TOOL_FAILURES_BEFORE_ESCALATION:
                    logger.warning(
                        "Инструмент %s ассистента %s отказал %d раза подряд — эскалация",
                        call.name,
                        assistant.id,
                        failures,
                    )
                if "error" in outcome:
                    continue
                tool_used = True
                if outcome.get(LLM_TOOL_COMMITTED_KEY) is True:
                    # Удержание или запись действительно есть — только теперь текст модели
                    # «окно удержано», «вы записаны» не выдумка.
                    committed = True
                reply = outcome.get(LLM_TOOL_CLIENT_REPLY_KEY)
                if isinstance(reply, str) and reply.strip():
                    client_reply = reply.strip()
            if lead is not None:
                break
        return ToolTurn(
            result=result,
            lead=lead,
            facts=BookingFacts(tool_used=tool_used, committed=committed, client_reply=client_reply),
            tool_failures=failures,
        )

    async def _call_module_tool(
        self,
        assistant: Assistant,
        *,
        name: str,
        handler: LLMToolHandler | None,
        arguments: dict[str, Any],
        context: module_runtime.LLMToolContext | None,
    ) -> dict[str, Any]:
        """Вызов инструмента модуля: сбой или таймаут — структура для модели, не обрыв."""
        if handler is None or context is None:
            logger.warning("Инструмент %s ассистента %s не объявлен модулем", name, assistant.id)
            return _tool_error("unknown_tool", "Инструмент недоступен, ответь клиенту без него")
        try:
            async with asyncio.timeout(TOOL_TIMEOUT_SECONDS):
                outcome = await handler(context, dict(arguments))
        except TimeoutError:
            logger.warning(
                "Инструмент %s ассистента %s превысил таймаут %s с",
                name,
                assistant.id,
                TOOL_TIMEOUT_SECONDS,
            )
            return _tool_error("tool_timeout", "Инструмент не ответил вовремя")
        except Exception:
            logger.warning("Инструмент %s ассистента %s упал", name, assistant.id, exc_info=True)
            return _tool_error("tool_failed", "Инструмент не смог выполнить запрос")
        if not isinstance(outcome, dict):
            logger.warning("Инструмент %s ассистента %s вернул не словарь", name, assistant.id)
            return _tool_error("tool_failed", "Инструмент вернул неверный результат")
        return outcome

    async def _respond(
        self,
        chat: ChatModel,
        messages: list[LLMMessage],
        *,
        model: str,
        tools: list[dict[str, Any]],
    ) -> ChatResult:
        """С инструментом — `chat_with_tools`, без него — прежний простой ответ."""
        if not tools:
            return ChatResult(content=await chat.chat(messages, model=model))
        return await chat.chat_with_tools(messages, model=model, tools=tools)

    async def _guard_outbound(
        self,
        *,
        assistant: Assistant,
        chat: ChatModel,
        messages: list[LLMMessage],
        result: ChatResult,
        model: str,
        lead_tool: bool,
        tools: list[dict[str, Any]],
        topic: str,
        fallback: bool,
        context_chunks: list[str],
        module_hints: list[str],
    ) -> tuple[ChatResult, str | None]:
        """Проверяет ответ модели: одна регенерация с усиленной политикой, затем отказ."""
        verdict = check_outbound(result.content or "")
        if not verdict.blocked:
            return result, None
        await self._record_guard(assistant, "out", verdict.reason, outbound_snippet(result.content))
        logger.warning(
            "guard_out: ассистент %s, причина %s — повторная генерация",
            assistant.id,
            verdict.reason,
        )
        retry_messages = list(messages)
        retry_messages[0] = {
            "role": "system",
            "content": build_system_prompt(
                assistant,
                context_chunks=context_chunks,
                fallback=fallback,
                lead_tool=lead_tool,
                topic=topic,
                reinforced=True,
                module_hints=module_hints,
            ),
        }
        retry = await self._respond(chat, retry_messages, model=model, tools=tools)
        retry_verdict = check_outbound(retry.content or "")
        if not retry_verdict.blocked:
            return retry, None
        await self._record_guard(
            assistant, "out", retry_verdict.reason, outbound_snippet(retry.content)
        )
        logger.warning(
            "guard_out: ассистент %s, повторная причина %s — шаблонный отказ",
            assistant.id,
            retry_verdict.reason,
        )
        return retry, guard_refusal(retry_verdict.reason, topic)

    async def _guard_inbound_answer(
        self, assistant: Assistant, verdict: GuardVerdict, question: str
    ) -> ChatAnswer:
        """Отказ вход-гарда: событие в журнал, модель не вызывается."""
        logger.warning("guard_in: ассистент %s, причина %s", assistant.id, verdict.reason)
        await self._record_guard(assistant, "in", verdict.reason, inbound_snippet(question))
        return ChatAnswer(answer=verdict.reply, sources=[], fallback=False)

    async def _record_guard(
        self, assistant: Assistant, kind: str, reason: str, snippet: str
    ) -> None:
        """Срабатывание страховки в журнале; сбой записи не ломает ответ."""
        if self._session is None:
            return
        try:
            await chat_repository.create_guard_event(
                self._session,
                assistant_id=assistant.id,
                kind=kind,
                reason=reason,
                snippet=snippet,
            )
        except Exception:
            logger.warning(
                "Событие страховки ассистента %s не сохранено", assistant.id, exc_info=True
            )

    async def _create_lead(
        self,
        *,
        assistant: Assistant,
        arguments: dict[str, Any],
        conversation_id: UUID | None,
        bot_user_id: UUID | None,
        external_user_id: str,
        channel: Channel,
    ) -> ChatAnswer:
        """Заявка из свободного диалога: сохраняем и отвечаем по факту доставки."""
        fields = lead_fields_from_arguments(arguments)
        if fields is None or self._session is None:
            logger.info(
                "Заявка ассистента %s: в вызове create_lead нет услуги или способа связи",
                assistant.id,
            )
            return ChatAnswer(answer=LEAD_ASK_DETAILS_REPLY, sources=[], fallback=False)
        outcome = await CreateLeadAction(self._session, factory=self._telegram_factory).handle(
            assistant=assistant,
            command=LeadCommand(
                source=LeadSource.CHAT,
                channel=channel,
                external_user_id=external_user_id,
                client_name=fields.client_name,
                contact=fields.contact,
                service=fields.service,
                preferred_time=fields.preferred_time,
                comment=fields.comment,
                details=fields.details,
                conversation_id=conversation_id,
                bot_user_id=bot_user_id,
                deliver=self._deliver_leads,
            ),
        )
        lead = outcome.lead
        return ChatAnswer(
            answer=(
                LEAD_DELIVERED_REPLY
                if lead.delivery_status in DELIVERED_STATUSES
                else LEAD_NOT_DELIVERED_REPLY
            ),
            sources=[],
            fallback=False,
            lead_id=lead.id,
            lead_delivery_status=lead.delivery_status,
        )

    @staticmethod
    def _guard_lead_claim(assistant: Assistant, text: str) -> str:
        """Обещание передачи без вызова инструмента вырезается из ответа."""
        if not claims_lead_sent(text):
            return text
        logger.warning(
            "lead_claim_without_action: ассистент %s сообщил о передаче заявки "
            "без вызова инструмента",
            assistant.id,
        )
        stripped = strip_lead_claims(text)
        return stripped if has_substance(stripped) else LEAD_ASK_DETAILS_REPLY

    async def _guard_booking_reply(
        self, assistant: Assistant, text: str, *, facts: BookingFacts
    ) -> str:
        """Обещания записи, окна и подтверждения человеком вырезаются из ответа.

        Если после вырезания смысла не осталось, клиент получает честный текст по
        фактическому состоянию из ответа инструмента.
        """
        verdict = check_booking_reply(text, facts=facts)
        if not verdict.changed:
            return text
        for reason in verdict.reasons:
            fragments = " … ".join(
                sentence for item_reason, sentence in verdict.removed if item_reason == reason
            )
            await self._record_guard(assistant, "out", reason, fragments[:500])
        logger.warning(
            "booking_guard: ассистент %s, причины %s — ответ исправлен",
            assistant.id,
            ", ".join(verdict.reasons),
        )
        return verdict.text


def _optional_int(value: Any) -> int | None:
    if value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _call_id(call: ToolCall, step: int, index: int) -> str:
    """Идентификатор вызова: из ответа модели, а без него — свой стабильный."""
    return call.id.strip() or f"call_{step}_{index}"


def _assistant_tool_message(result: ChatResult, call_ids: list[str]) -> LLMMessage:
    """Сообщение модели с вызовами: без него провайдер не свяжет результаты инструментов."""
    return {
        "role": "assistant",
        "content": result.content or "",
        "tool_calls": [
            {
                "id": call_id,
                "type": "function",
                "function": {
                    "name": call.name,
                    "arguments": json.dumps(call.arguments, ensure_ascii=False),
                },
            }
            for call, call_id in zip(result.tool_calls, call_ids, strict=True)
        ],
    }


def _tool_error(code: str, message: str) -> dict[str, Any]:
    """Ошибка инструмента для модели: структура, а не текст исключения."""
    return {"error": {"code": code, "message": message}}


def _is_tool_failure(outcome: dict[str, Any]) -> bool:
    """Сбой вызова, а не типизированный ответ модуля: занятый слот сбоем не считается."""
    error = outcome.get("error")
    return isinstance(error, dict) and error.get("code") in TOOL_FAILURE_CODES
