"""Протоколы LLM-слоя: в тестах подменяются фейками."""

from dataclasses import dataclass, field
from typing import Any, Protocol


class Embedder(Protocol):
    """Получение векторов для списка текстов."""

    async def embed_texts(self, texts: list[str]) -> list[list[float]]: ...


@dataclass(frozen=True)
class ToolCall:
    """Вызов инструмента моделью: имя функции и разобранные аргументы."""

    name: str
    arguments: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ChatResult:
    """Ответ модели: текст и, если модель решила действовать, вызовы инструментов."""

    content: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)


class ChatModel(Protocol):
    """Чат-модель: OpenAI-совместимые сообщения, ответ строкой или с вызовом инструментов.

    `chat` остаётся простым путём для классификатора, тегирования и генерации текста;
    `chat_with_tools` — для диалога, где модели разрешено вызвать инструмент.
    """

    async def chat(self, messages: list[dict[str, str]], *, model: str) -> str: ...

    async def chat_with_tools(
        self,
        messages: list[dict[str, str]],
        *,
        model: str,
        tools: list[dict[str, Any]],
    ) -> ChatResult: ...
