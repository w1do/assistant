"""RAG-пайплайн: эмбеддинг вопроса → Qdrant → ответ LLM (строго/fallback/по промпту)."""

import logging
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from app.core.config import Settings
from app.modules.assistants.models import Assistant
from app.modules.chat.escalation import requests_human
from app.modules.chat.prompts import (
    HUMAN_TRANSFER_REPLY,
    UNCERTAIN_NOTE,
    build_system_prompt,
)
from app.modules.workspaces.models import Workspace
from app.shared.llm.base import ChatModel, Embedder
from app.shared.llm.resolver import LLMCredentials, resolve_llm_credentials
from app.shared.vector.base import VectorStore

logger = logging.getLogger(__name__)

EmbedderFactory = Callable[[str], Embedder]
ChatClientFactory = Callable[[LLMCredentials], ChatModel]

NEUTRAL_EMPTY_ANSWER = "Не нашёл подходящего ответа — попробуйте переформулировать вопрос."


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


class ChatPipeline:
    """Общий пайплайн для Telegram и тест-чата."""

    def __init__(
        self,
        *,
        settings: Settings,
        embedder_factory: EmbedderFactory,
        chat_factory: ChatClientFactory,
        vector_store: VectorStore,
    ) -> None:
        self._settings = settings
        self._embedder_factory = embedder_factory
        self._chat_factory = chat_factory
        self._vector_store = vector_store

    async def answer(
        self,
        *,
        assistant: Assistant,
        workspace: Workspace,
        question: str,
        history: list[dict[str, str]] | None = None,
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

        messages: list[dict[str, str]] = [
            {
                "role": "system",
                "content": build_system_prompt(
                    assistant,
                    context_chunks=[
                        str(result.get("payload", {}).get("text", "")) for result in context_results
                    ],
                    fallback=fallback,
                ),
            }
        ]
        for item in (history or [])[-self._settings.history_limit :]:
            if item.get("role") in {"user", "assistant"} and item.get("content"):
                messages.append({"role": item["role"], "content": str(item["content"])})
        messages.append({"role": "user", "content": question})

        answer = await chat.chat(messages, model=credentials.chat_model)
        text = (answer or "").strip() or NEUTRAL_EMPTY_ANSWER
        if fallback:
            text = f"{text}\n\n{UNCERTAIN_NOTE}"
        return ChatAnswer(answer=text, sources=sources, fallback=fallback)


def _optional_int(value: Any) -> int | None:
    if value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None
