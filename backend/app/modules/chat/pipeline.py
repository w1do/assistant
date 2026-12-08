"""RAG-пайплайн: эмбеддинг вопроса → Qdrant → ответ LLM (строго/fallback/по промпту).

Модели разрешён один инструмент — `create_lead`: заявка сохраняется в ядровой таблице
`leads`, карточка уходит администраторам, а ответ клиенту строится по факту доставки.
Текст модели, где заявка «передана» без вызова инструмента, вырезается guard'ом.
"""

import logging
from collections.abc import Callable
from dataclasses import dataclass, replace
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.modules.assistants.models import Assistant
from app.modules.chat.escalation import requests_human
from app.modules.chat.lead_guard import claims_lead_sent, has_substance, strip_lead_claims
from app.modules.chat.prompts import (
    HUMAN_TRANSFER_REPLY,
    LEAD_ASK_DETAILS_REPLY,
    LEAD_DELIVERED_REPLY,
    LEAD_NOT_DELIVERED_REPLY,
    build_system_prompt,
)
from app.modules.leads.actions.create_lead_action import (
    CreateLeadAction,
    LeadCommand,
    lead_fields_from_arguments,
)
from app.modules.telegram.deps import TelegramClientFactory
from app.modules.workspaces.models import Workspace
from app.shared.enums import Channel, LeadDeliveryStatus, LeadSource
from app.shared.llm.base import ChatModel, ChatResult, Embedder
from app.shared.llm.resolver import LLMCredentials, resolve_llm_credentials
from app.shared.vector.base import VectorStore

logger = logging.getLogger(__name__)

EmbedderFactory = Callable[[str], Embedder]
ChatClientFactory = Callable[[LLMCredentials], ChatModel]

NEUTRAL_EMPTY_ANSWER = "Не нашёл подходящего ответа — попробуйте переформулировать вопрос."

LEAD_TOOL_NAME = "create_lead"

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
    ) -> ChatAnswer:
        if requests_human(question):
            return ChatAnswer(
                answer=HUMAN_TRANSFER_REPLY,
                sources=[],
                fallback=False,
                escalated=True,
                escalation_reason="human_request",
            )

        credentials = resolve_llm_credentials(workspace, self._settings)
        embedder = self._embedder_factory(credentials.api_key)
        chat = self._chat_factory(credentials)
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
        messages: list[dict[str, str]] = [
            {
                "role": "system",
                "content": build_system_prompt(
                    assistant,
                    context_chunks=[
                        str(result.get("payload", {}).get("text", "")) for result in context_results
                    ],
                    fallback=fallback,
                    lead_tool=lead_tool,
                ),
            }
        ]
        for item in (history or [])[-self._settings.history_limit :]:
            if item.get("role") in {"user", "assistant"} and item.get("content"):
                messages.append({"role": item["role"], "content": str(item["content"])})
        messages.append({"role": "user", "content": question})

        result = await self._respond(
            chat, messages, model=credentials.chat_model, lead_tool=lead_tool
        )
        tool_call = next((call for call in result.tool_calls if call.name == LEAD_TOOL_NAME), None)
        if tool_call is not None:
            lead_answer = await self._create_lead(
                assistant=assistant,
                arguments=tool_call.arguments,
                conversation_id=conversation_id,
                bot_user_id=bot_user_id,
                external_user_id=external_user_id,
                channel=channel,
            )
            return replace(lead_answer, sources=sources, fallback=fallback)

        text = (result.content or "").strip() or NEUTRAL_EMPTY_ANSWER
        return ChatAnswer(
            answer=self._guard_lead_claim(assistant, text), sources=sources, fallback=fallback
        )

    async def _respond(
        self,
        chat: ChatModel,
        messages: list[dict[str, str]],
        *,
        model: str,
        lead_tool: bool,
    ) -> ChatResult:
        """С инструментом — `chat_with_tools`, без него — прежний простой ответ."""
        if not lead_tool:
            return ChatResult(content=await chat.chat(messages, model=model))
        return await chat.chat_with_tools(messages, model=model, tools=[LEAD_TOOL])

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


def _optional_int(value: Any) -> int | None:
    if value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None
