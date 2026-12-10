"""HTTP-клиент OpenCode Go (OpenAI-совместимые /embeddings и /chat/completions)."""

import base64
import json
import logging
from collections.abc import Sequence
from typing import Any

import httpx

from app.core.errors import LLMNotConfiguredError, LLMProviderError
from app.shared.llm.base import ChatResult, Embedder, ImagePart, LLMMessage, ToolCall

logger = logging.getLogger(__name__)


class OpenCodeGoClient:
    def __init__(
        self,
        *,
        base_url: str,
        api_key: str,
        timeout: float = 60.0,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._api_key = api_key
        self._timeout = timeout
        self._http_client = http_client

    @property
    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self._api_key}"}

    def _ensure_configured(self) -> None:
        if not self._base_url or not self._api_key:
            raise LLMNotConfiguredError()

    async def _post(self, path: str, payload: dict) -> dict:
        self._ensure_configured()
        try:
            if self._http_client is not None:
                response = await self._http_client.post(
                    f"{self._base_url}{path}",
                    json=payload,
                    headers=self._headers,
                    timeout=self._timeout,
                )
            else:
                async with httpx.AsyncClient(timeout=self._timeout) as client:
                    response = await client.post(
                        f"{self._base_url}{path}",
                        json=payload,
                        headers=self._headers,
                    )
        except httpx.HTTPError as exc:
            raise LLMProviderError("LLM-провайдер недоступен, попробуйте позже") from exc
        if response.status_code >= 400:
            raise LLMProviderError(
                f"LLM-провайдер вернул ошибку {response.status_code}, попробуйте позже"
            )
        return response.json()

    async def embeddings(self, texts: list[str], *, model: str) -> list[list[float]]:
        data = await self._post("/embeddings", {"model": model, "input": texts})
        items = sorted(data.get("data", []), key=lambda item: item.get("index", 0))
        vectors = [item.get("embedding", []) for item in items]
        if len(vectors) != len(texts):
            raise LLMProviderError("LLM-провайдер вернул неверное число векторов")
        return vectors

    async def chat(self, messages: list[dict[str, str]], *, model: str) -> str:
        data = await self._post("/chat/completions", {"model": model, "messages": messages})
        choices = data.get("choices") or []
        if not choices:
            raise LLMProviderError("LLM-провайдер вернул пустой ответ")
        return str(choices[0].get("message", {}).get("content", ""))

    async def chat_with_tools(
        self,
        messages: list[LLMMessage],
        *,
        model: str,
        tools: list[dict[str, Any]],
    ) -> ChatResult:
        """Ответ с инструментами: модель сама решает, вызвать функцию или ответить текстом."""
        data = await self._post(
            "/chat/completions",
            {
                "model": model,
                "messages": messages,
                "tools": tools,
                "tool_choice": "auto",
            },
        )
        choices = data.get("choices") or []
        if not choices:
            raise LLMProviderError("LLM-провайдер вернул пустой ответ")
        message = choices[0].get("message") or {}
        content = str(message.get("content") or "")
        return ChatResult(content=content, tool_calls=_tool_calls(message.get("tool_calls")))

    async def chat_vision(
        self,
        *,
        system: str,
        text: str,
        images: Sequence[ImagePart],
        model: str,
        max_tokens: int = 800,
    ) -> str:
        """Ответ по картинкам: system и user с текстом и data-URL изображений.

        `max_tokens` отправляется всегда: у reasoning-моделей с малым лимитом `content`
        приходит пустым, поэтому по умолчанию 800.
        """
        content: list[dict[str, Any]] = [{"type": "text", "text": text}]
        for image in images:
            content.append(
                {
                    "type": "image_url",
                    "image_url": {"url": _data_url(image)},
                }
            )
        data = await self._post(
            "/chat/completions",
            {
                "model": model,
                "max_tokens": max_tokens,
                "messages": [
                    {"role": "system", "content": system},
                    {"role": "user", "content": content},
                ],
            },
        )
        choices = data.get("choices") or []
        if not choices:
            raise LLMProviderError("LLM-провайдер вернул пустой ответ")
        answer = str(choices[0].get("message", {}).get("content") or "")
        if not answer.strip():
            # Пустой content — брак модели, а не ответ: вызывающий код не должен его разбирать.
            raise LLMProviderError("LLM-провайдер вернул пустой ответ")
        return answer


def _data_url(image: ImagePart) -> str:
    """Картинка как data-URL: провайдер не умеет принимать байты напрямую."""
    encoded = base64.b64encode(image.data).decode("ascii")
    return f"data:{image.mime_type};base64,{encoded}"


def _tool_calls(raw_calls: Any) -> list[ToolCall]:
    """Разбор `message.tool_calls`; битые аргументы не ломают ответ модели."""
    calls: list[ToolCall] = []
    for raw in raw_calls or []:
        if not isinstance(raw, dict):
            continue
        function = raw.get("function")
        if not isinstance(function, dict):
            continue
        name = str(function.get("name") or "").strip()
        if not name:
            continue
        raw_arguments = function.get("arguments")
        try:
            arguments = json.loads(raw_arguments) if isinstance(raw_arguments, str) else {}
        except ValueError:
            logger.warning("LLM: аргументы инструмента %s не разобраны как JSON", name)
            arguments = {}
        calls.append(
            ToolCall(
                name=name,
                arguments=arguments if isinstance(arguments, dict) else {},
                id=str(raw.get("id") or "").strip(),
            )
        )
    return calls


class OpenCodeGoEmbedder(Embedder):
    def __init__(self, client: OpenCodeGoClient, *, model: str) -> None:
        self._client = client
        self._model = model

    async def embed_texts(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        return await self._client.embeddings(texts, model=self._model)
