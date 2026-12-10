"""Протоколы LLM-слоя: в тестах подменяются фейками."""

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol

# Сообщение диалога для OpenAI-совместимого API: у ответа модели с инструментами есть
# `tool_calls`, у результата инструмента — роль `tool`, `tool_call_id` и текст.
LLMMessage = dict[str, Any]


class Embedder(Protocol):
    """Получение векторов для списка текстов."""

    async def embed_texts(self, texts: list[str]) -> list[list[float]]: ...


@dataclass(frozen=True)
class ImagePart:
    """Картинка для модели: байты файла и MIME-тип (image/jpeg, image/png, image/webp)."""

    data: bytes
    mime_type: str


@dataclass(frozen=True)
class ToolCall:
    """Вызов инструмента моделью: имя функции, разобранные аргументы и id вызова.

    `id` приходит от провайдера и связывает результат инструмента с вызовом; фейки
    и провайдеры без id оставляют пустую строку — пайплайн подставит свой.
    """

    name: str
    arguments: dict[str, Any] = field(default_factory=dict)
    id: str = ""


@dataclass(frozen=True)
class ChatResult:
    """Ответ модели: текст и, если модель решила действовать, вызовы инструментов."""

    content: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)


class ChatModel(Protocol):
    """Чат-модель: OpenAI-совместимые сообщения, ответ строкой или с вызовом инструментов.

    `chat` остаётся простым путём для классификатора, тегирования и генерации текста;
    `chat_with_tools` — для диалога, где модели разрешено вызвать инструмент.
    `chat_vision` — разбор картинок: чек, скриншот, фото документа.
    """

    async def chat(self, messages: list[dict[str, str]], *, model: str) -> str: ...

    async def chat_with_tools(
        self,
        messages: list[LLMMessage],
        *,
        model: str,
        tools: list[dict[str, Any]],
    ) -> ChatResult: ...

    async def chat_vision(
        self,
        *,
        system: str,
        text: str,
        images: Sequence[ImagePart],
        model: str,
        max_tokens: int = 800,
    ) -> str: ...
