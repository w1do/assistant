"""Резолвер LLM: настройки Workspace → глобальные ENV → llm_not_configured."""

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import get_settings
from app.core.crypto import SecretCipher
from app.core.errors import LLMNotConfiguredError
from app.modules.users.repository import create_user
from app.modules.workspaces.models import Workspace
from app.shared.llm.base import ChatResult
from app.shared.llm.client import OllamaEmbedder, OpenCodeGoEmbedder
from app.shared.llm.deps import build_chat_client_factory, build_embedder_factory
from app.shared.llm.resolver import (
    embedding_signature,
    resolve_llm_api_key,
    resolve_llm_credentials,
)
from app.shared.llm.tagging import global_api_key, tag_text


@pytest.fixture(autouse=True)
def llm_env(monkeypatch) -> None:
    monkeypatch.setenv("OPENCODE_GO_BASE_URL", "https://llm.test/v1")
    monkeypatch.setenv("OPENCODE_GO_API_KEY", "global-key")
    monkeypatch.setenv("LLM_CHAT_MODEL", "chat-model")
    monkeypatch.setenv("LLM_EMBEDDING_MODEL", "embedding-model")
    monkeypatch.setenv("LLM_TAGGING_MODEL", "tag-model")
    monkeypatch.setenv("EMBEDDING_DIM", "8")
    # Нейтрализуем значения из окружения разработчика: тесты не зависят от них.
    monkeypatch.setenv("LLM_CHAT_BASE_URL", "")
    monkeypatch.setenv("LLM_CHAT_API_KEY", "")
    monkeypatch.setenv("LLM_EMBEDDING_BASE_URL", "")
    monkeypatch.setenv("LLM_EMBEDDING_API_KEY", "")
    monkeypatch.setenv("LLM_EMBEDDING_PROVIDER", "openai")
    get_settings.cache_clear()
    yield


def _encrypt(key: str) -> str:
    return SecretCipher.from_settings(get_settings()).encrypt(key)


async def _workspace_with_key(
    session_factory: async_sessionmaker[AsyncSession], *, key: str | None, **extra
) -> Workspace:
    async with session_factory() as session:
        user = await create_user(
            session,
            email="resolver@example.com",
            password_hash="hash",
            full_name="Resolver",
        )
        workspace = Workspace(
            name="Резолвер",
            slug="resolver",
            owner_id=user.id,
            llm_api_key_encrypted=_encrypt(key) if key else None,
            **extra,
        )
        session.add(workspace)
        await session.commit()
        return workspace


async def test_workspace_key_wins_over_global(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    workspace = await _workspace_with_key(session_factory, key="workspace-key")
    credentials = resolve_llm_credentials(workspace, get_settings())
    assert credentials.api_key == "workspace-key"
    assert credentials.base_url == "https://llm.test/v1"
    assert credentials.chat_model == "chat-model"
    assert credentials.embedding_model == "embedding-model"
    assert credentials.tagging_model == "tag-model"
    assert credentials.embedding_dim == 8


async def test_global_key_fallback(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    workspace = await _workspace_with_key(session_factory, key=None)
    assert resolve_llm_api_key(workspace, get_settings()) == "global-key"
    assert resolve_llm_api_key(None, get_settings()) == "global-key"


async def test_llm_not_configured(
    session_factory: async_sessionmaker[AsyncSession], monkeypatch
) -> None:
    monkeypatch.delenv("OPENCODE_GO_API_KEY", raising=False)
    get_settings.cache_clear()
    workspace = await _workspace_with_key(session_factory, key=None)
    with pytest.raises(LLMNotConfiguredError) as error:
        resolve_llm_api_key(workspace, get_settings())
    assert error.value.code == "llm_not_configured"

    monkeypatch.delenv("OPENCODE_GO_BASE_URL", raising=False)
    get_settings.cache_clear()
    with pytest.raises(LLMNotConfiguredError):
        resolve_llm_credentials(None, get_settings())


async def test_chat_override_routes_chat_only(
    session_factory: async_sessionmaker[AsyncSession], monkeypatch
) -> None:
    monkeypatch.setenv("LLM_CHAT_BASE_URL", "https://chat.test/v1")
    monkeypatch.setenv("LLM_CHAT_API_KEY", "chat-key")
    get_settings.cache_clear()
    workspace = await _workspace_with_key(session_factory, key="workspace-key")
    settings = get_settings()
    credentials = resolve_llm_credentials(workspace, settings)
    assert credentials.chat_base_url == "https://chat.test/v1"
    assert credentials.chat_api_key == "chat-key"
    # Эмбеддинги и vision остаются на глобальном провайдере с ключом Workspace.
    assert credentials.base_url == "https://llm.test/v1"
    assert credentials.api_key == "workspace-key"

    chat = build_chat_client_factory(settings)(credentials)
    assert chat._base_url == "https://chat.test/v1"
    assert chat._api_key == "chat-key"
    embedder = build_embedder_factory(settings)(credentials)
    assert isinstance(embedder, OpenCodeGoEmbedder)
    assert embedder._client._base_url == "https://llm.test/v1"
    assert embedder._client._api_key == "workspace-key"


async def test_chat_override_without_key_raises(
    session_factory: async_sessionmaker[AsyncSession], monkeypatch
) -> None:
    """Глобальный ключ не отправляется на чужой чат-эндпоинт без LLM_CHAT_API_KEY."""
    monkeypatch.setenv("LLM_CHAT_BASE_URL", "https://chat.test/v1")
    get_settings.cache_clear()
    workspace = await _workspace_with_key(session_factory, key="workspace-key")
    with pytest.raises(LLMNotConfiguredError):
        resolve_llm_credentials(workspace, get_settings())


async def test_chat_override_without_any_key_raises(
    session_factory: async_sessionmaker[AsyncSession], monkeypatch
) -> None:
    monkeypatch.setenv("LLM_CHAT_BASE_URL", "https://chat.test/v1")
    monkeypatch.delenv("OPENCODE_GO_API_KEY", raising=False)
    get_settings.cache_clear()
    workspace = await _workspace_with_key(session_factory, key="workspace-key")
    with pytest.raises(LLMNotConfiguredError):
        resolve_llm_credentials(workspace, get_settings())


async def test_without_chat_override_behavior_unchanged(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    workspace = await _workspace_with_key(session_factory, key="workspace-key")
    credentials = resolve_llm_credentials(workspace, get_settings())
    assert credentials.chat_base_url == credentials.base_url == "https://llm.test/v1"
    assert credentials.chat_api_key == credentials.api_key == "workspace-key"


async def test_workspace_chat_override_wins_over_global_env(
    session_factory: async_sessionmaker[AsyncSession], monkeypatch
) -> None:
    monkeypatch.setenv("LLM_CHAT_BASE_URL", "https://global-chat.test/v1")
    monkeypatch.setenv("LLM_CHAT_API_KEY", "global-chat-key")
    get_settings.cache_clear()
    workspace = await _workspace_with_key(
        session_factory,
        key="workspace-key",
        llm_chat_base_url="https://ws-chat.test/v1",
        llm_chat_model="ws-chat-model",
        llm_chat_api_key_encrypted=_encrypt("ws-chat-key"),
    )
    credentials = resolve_llm_credentials(workspace, get_settings())
    assert credentials.chat_base_url == "https://ws-chat.test/v1"
    assert credentials.chat_api_key == "ws-chat-key"
    assert credentials.chat_model == "ws-chat-model"


async def test_workspace_chat_key_falls_back_to_workspace_general_key(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    workspace = await _workspace_with_key(
        session_factory,
        key="workspace-key",
        llm_chat_base_url="https://ws-chat.test/v1",
    )
    credentials = resolve_llm_credentials(workspace, get_settings())
    assert credentials.chat_base_url == "https://ws-chat.test/v1"
    assert credentials.chat_api_key == "workspace-key"


async def test_workspace_chat_override_without_keys_does_not_leak_global(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    workspace = await _workspace_with_key(
        session_factory,
        key=None,
        llm_chat_base_url="https://ws-chat.test/v1",
    )
    with pytest.raises(LLMNotConfiguredError):
        resolve_llm_credentials(workspace, get_settings())


async def test_embedding_defaults_use_global_provider(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    workspace = await _workspace_with_key(session_factory, key="workspace-key")
    credentials = resolve_llm_credentials(workspace, get_settings())
    assert credentials.embedding_provider == "openai"
    assert credentials.embedding_base_url == "https://llm.test/v1"
    assert credentials.embedding_api_key == "workspace-key"
    assert credentials.embedding_model == "embedding-model"


async def test_global_embedding_override(
    session_factory: async_sessionmaker[AsyncSession], monkeypatch
) -> None:
    monkeypatch.setenv("LLM_EMBEDDING_BASE_URL", "https://embed.test/v1")
    monkeypatch.setenv("LLM_EMBEDDING_API_KEY", "embed-key")
    get_settings.cache_clear()
    workspace = await _workspace_with_key(session_factory, key="workspace-key")
    settings = get_settings()
    credentials = resolve_llm_credentials(workspace, settings)
    assert credentials.embedding_base_url == "https://embed.test/v1"
    assert credentials.embedding_api_key == "embed-key"
    # Общий ключ Workspace на чужой эндпоинт эмбеддингов не утекает.
    assert credentials.api_key == "workspace-key"
    embedder = build_embedder_factory(settings)(credentials)
    assert isinstance(embedder, OpenCodeGoEmbedder)
    assert embedder._client._base_url == "https://embed.test/v1"
    assert embedder._client._api_key == "embed-key"
    assert embedder._model == "embedding-model"


async def test_global_embedding_override_without_key_raises(
    session_factory: async_sessionmaker[AsyncSession], monkeypatch
) -> None:
    monkeypatch.setenv("LLM_EMBEDDING_BASE_URL", "https://embed.test/v1")
    get_settings.cache_clear()
    workspace = await _workspace_with_key(session_factory, key="workspace-key")
    with pytest.raises(LLMNotConfiguredError):
        resolve_llm_credentials(workspace, get_settings())


async def test_workspace_embedding_override_wins_over_global_env(
    session_factory: async_sessionmaker[AsyncSession], monkeypatch
) -> None:
    monkeypatch.setenv("LLM_EMBEDDING_BASE_URL", "https://global-embed.test/v1")
    monkeypatch.setenv("LLM_EMBEDDING_API_KEY", "global-embed-key")
    get_settings.cache_clear()
    workspace = await _workspace_with_key(
        session_factory,
        key="workspace-key",
        llm_embedding_base_url="https://ws-embed.test/v1",
        llm_embedding_model="ws-embed-model",
        llm_embedding_api_key_encrypted=_encrypt("ws-embed-key"),
    )
    credentials = resolve_llm_credentials(workspace, get_settings())
    assert credentials.embedding_base_url == "https://ws-embed.test/v1"
    assert credentials.embedding_api_key == "ws-embed-key"
    assert credentials.embedding_model == "ws-embed-model"


async def test_workspace_embedding_endpoint_uses_global_embedding_key(
    session_factory: async_sessionmaker[AsyncSession], monkeypatch
) -> None:
    monkeypatch.setenv("LLM_EMBEDDING_API_KEY", "global-embed-key")
    get_settings.cache_clear()
    workspace = await _workspace_with_key(
        session_factory,
        key="workspace-key",
        llm_embedding_base_url="https://ws-embed.test/v1",
    )
    credentials = resolve_llm_credentials(workspace, get_settings())
    assert credentials.embedding_base_url == "https://ws-embed.test/v1"
    assert credentials.embedding_api_key == "global-embed-key"


async def test_workspace_embedding_override_without_key_raises(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    workspace = await _workspace_with_key(
        session_factory,
        key="workspace-key",
        llm_embedding_base_url="https://ws-embed.test/v1",
    )
    with pytest.raises(LLMNotConfiguredError):
        resolve_llm_credentials(workspace, get_settings())


async def test_ollama_workspace_provider_without_key(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    workspace = await _workspace_with_key(
        session_factory,
        key="workspace-key",
        llm_embedding_provider="ollama",
        llm_embedding_base_url="https://ollama.test/v1",
        llm_embedding_model="nomic-embed-text",
    )
    settings = get_settings()
    credentials = resolve_llm_credentials(workspace, settings)
    assert credentials.embedding_provider == "ollama"
    assert credentials.embedding_base_url == "https://ollama.test/v1"
    assert credentials.embedding_api_key == ""
    embedder = build_embedder_factory(settings)(credentials)
    assert isinstance(embedder, OllamaEmbedder)
    # Суффикс /v1 срезан: API Ollama живёт на /api/embed.
    assert embedder._client._base_url == "https://ollama.test"
    assert "Authorization" not in embedder._client._headers
    assert embedder._model == "nomic-embed-text"


async def test_ollama_global_provider_without_key(
    session_factory: async_sessionmaker[AsyncSession], monkeypatch
) -> None:
    monkeypatch.setenv("LLM_EMBEDDING_PROVIDER", "ollama")
    monkeypatch.setenv("LLM_EMBEDDING_BASE_URL", "https://ollama.test")
    get_settings.cache_clear()
    workspace = await _workspace_with_key(session_factory, key="workspace-key")
    credentials = resolve_llm_credentials(workspace, get_settings())
    assert credentials.embedding_provider == "ollama"
    assert credentials.embedding_api_key == ""
    assert credentials.embedding_base_url == "https://ollama.test"


async def test_embedding_signature_components() -> None:
    assert embedding_signature("openai", "https://llm.test/v1", "model") == (
        "openai|https://llm.test/v1|model"
    )
    assert embedding_signature("openai", "https://llm.test/v1", "model") != embedding_signature(
        "ollama", "https://llm.test/v1", "model"
    )


async def test_tagging_always_uses_global_key(monkeypatch) -> None:
    assert global_api_key() == "global-key"
    monkeypatch.delenv("OPENCODE_GO_API_KEY", raising=False)
    get_settings.cache_clear()
    with pytest.raises(LLMNotConfiguredError):
        global_api_key()


async def test_tag_text_parses_answer() -> None:
    class FakeClient:
        def __init__(self) -> None:
            self.models: list[str] = []

        async def chat(self, messages, *, model: str) -> str:
            self.models.append(model)
            return "доставка, оплата, возврат"

        async def chat_with_tools(self, messages, *, model, tools) -> ChatResult:
            return ChatResult(content=await self.chat(messages, model=model))

    client = FakeClient()
    tags = await tag_text("Хочу вернуть заказ", client=client)
    assert tags == ["доставка", "оплата", "возврат"]
    assert client.models == ["tag-model"]
