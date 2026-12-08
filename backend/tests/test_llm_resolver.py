"""Резолвер ключа LLM: ключ Workspace → глобальный → llm_not_configured."""

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import get_settings
from app.core.crypto import SecretCipher
from app.core.errors import LLMNotConfiguredError
from app.modules.users.repository import create_user
from app.modules.workspaces.models import Workspace
from app.shared.llm.base import ChatResult
from app.shared.llm.resolver import (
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
    get_settings.cache_clear()
    yield


async def _workspace_with_key(
    session_factory: async_sessionmaker[AsyncSession], *, key: str | None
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
            llm_api_key_encrypted=(
                SecretCipher.from_settings(get_settings()).encrypt(key) if key else None
            ),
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
