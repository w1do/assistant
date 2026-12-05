"""HTTP-клиент OpenCode Go (OpenAI-совместимые /embeddings и /chat/completions)."""

import httpx

from app.core.errors import LLMNotConfiguredError, LLMProviderError
from app.shared.llm.base import Embedder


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


class OpenCodeGoEmbedder(Embedder):
    def __init__(self, client: OpenCodeGoClient, *, model: str) -> None:
        self._client = client
        self._model = model

    async def embed_texts(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        return await self._client.embeddings(texts, model=self._model)
