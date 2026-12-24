"""Ollama-эмбеддер: /api/embed, батч, num_ctx, ретраи и отсутствие ключа."""

import json

import httpx
import pytest

from app.core.errors import LLMProviderError
from app.shared.llm.client import USER_AGENT, OllamaClient, OllamaEmbedder, ollama_base_url
from tests.test_llm_client import make_sleep_recorder, make_transport

BASE_URL = "https://ollama.test"
EMBED_ANSWER = {"embeddings": [[0.1, 0.2], [0.3, 0.4]]}
SINGLE_ANSWER = {"embeddings": [[0.1, 0.2]]}


def make_client(
    transport: httpx.MockTransport, *, api_key: str = "", base_url: str = BASE_URL
) -> OllamaClient:
    return OllamaClient(
        base_url=base_url,
        api_key=api_key,
        http_client=httpx.AsyncClient(transport=transport),
    )


async def test_embed_batch_payload_and_response() -> None:
    calls: list[httpx.Request] = []
    transport = make_transport([httpx.Response(200, json=EMBED_ANSWER)], calls)
    embedder = OllamaEmbedder(make_client(transport), model="nomic-embed-text", num_ctx=1024)

    vectors = await embedder.embed_texts(["первый", "второй"])

    assert vectors == [[0.1, 0.2], [0.3, 0.4]]
    assert len(calls) == 1
    request = calls[0]
    assert request.url.path == "/api/embed"
    assert request.headers["User-Agent"] == USER_AGENT
    assert "Authorization" not in request.headers
    payload = json.loads(request.content)
    assert payload == {
        "model": "nomic-embed-text",
        "input": ["первый", "второй"],
        "options": {"num_ctx": 1024},
        "truncate": True,
    }


async def test_empty_texts_skip_request() -> None:
    calls: list[httpx.Request] = []
    transport = make_transport([httpx.Response(200, json=EMBED_ANSWER)], calls)
    embedder = OllamaEmbedder(make_client(transport), model="m")
    assert await embedder.embed_texts([]) == []
    assert calls == []


async def test_api_key_sent_when_configured() -> None:
    calls: list[httpx.Request] = []
    transport = make_transport([httpx.Response(200, json=SINGLE_ANSWER)], calls)
    embedder = OllamaEmbedder(make_client(transport, api_key="ollama-key"), model="m")
    await embedder.embed_texts(["текст"])
    assert calls[0].headers["Authorization"] == "Bearer ollama-key"


def test_base_url_strips_v1_suffix() -> None:
    assert ollama_base_url("https://ollama.test/v1") == "https://ollama.test"
    assert ollama_base_url("https://ollama.test/v1/") == "https://ollama.test"
    assert ollama_base_url("https://ollama.test/") == "https://ollama.test"
    assert ollama_base_url("http://localhost:11434") == "http://localhost:11434"


async def test_retries_503_then_succeeds(monkeypatch: pytest.MonkeyPatch) -> None:
    sleeps = make_sleep_recorder(monkeypatch)
    calls: list[httpx.Request] = []
    transport = make_transport(
        [httpx.Response(503), httpx.Response(200, json=SINGLE_ANSWER)], calls
    )
    embedder = OllamaEmbedder(make_client(transport), model="m")
    vectors = await embedder.embed_texts(["текст"])
    assert vectors == [[0.1, 0.2]]
    assert len(calls) == 2
    assert sleeps == [1.0]


async def test_does_not_retry_401(monkeypatch: pytest.MonkeyPatch) -> None:
    sleeps = make_sleep_recorder(monkeypatch)
    calls: list[httpx.Request] = []
    transport = make_transport([httpx.Response(401)], calls)
    embedder = OllamaEmbedder(make_client(transport), model="m")
    with pytest.raises(LLMProviderError, match="вернул ошибку 401"):
        await embedder.embed_texts(["текст"])
    assert len(calls) == 1
    assert sleeps == []


async def test_wrong_vector_count_raises() -> None:
    calls: list[httpx.Request] = []
    transport = make_transport([httpx.Response(200, json={"embeddings": [[0.1]]})], calls)
    embedder = OllamaEmbedder(make_client(transport), model="m")
    with pytest.raises(LLMProviderError, match="неверное число векторов"):
        await embedder.embed_texts(["первый", "второй"])
