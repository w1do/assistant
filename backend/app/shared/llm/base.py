"""Протоколы LLM-слоя: в тестах подменяются фейками."""

from typing import Protocol


class Embedder(Protocol):
    """Получение векторов для списка текстов."""

    async def embed_texts(self, texts: list[str]) -> list[list[float]]: ...


class ChatModel(Protocol):
    """Чат-модель: OpenAI-совместимые сообщения, ответ строкой."""

    async def chat(self, messages: list[dict[str, str]], *, model: str) -> str: ...
