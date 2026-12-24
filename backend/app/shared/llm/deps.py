"""FastAPI-зависимости LLM: фабрики эмбеддера, чата и тегирования."""

from collections.abc import Callable
from typing import Annotated

from fastapi import Depends

from app.core.config import Settings, get_settings
from app.core.errors import LLMNotConfiguredError
from app.shared.llm.base import ChatModel, Embedder
from app.shared.llm.client import OllamaClient, OllamaEmbedder, OpenCodeGoClient, OpenCodeGoEmbedder
from app.shared.llm.resolver import LLMCredentials

EmbedderFactory = Callable[[LLMCredentials], Embedder]
ChatClientFactory = Callable[[LLMCredentials], ChatModel]


def build_embedder_factory(settings: Settings) -> EmbedderFactory:
    def factory(credentials: LLMCredentials) -> Embedder:
        if credentials.embedding_provider == "ollama":
            ollama = OllamaClient(
                base_url=credentials.embedding_base_url,
                api_key=credentials.embedding_api_key,
                timeout=settings.llm_timeout_seconds,
            )
            return OllamaEmbedder(
                ollama,
                model=credentials.embedding_model,
                num_ctx=credentials.embedding_num_ctx,
            )
        client = OpenCodeGoClient(
            base_url=credentials.embedding_base_url,
            api_key=credentials.embedding_api_key,
            timeout=settings.llm_timeout_seconds,
        )
        return OpenCodeGoEmbedder(client, model=credentials.embedding_model)

    return factory


def build_chat_client_factory(settings: Settings) -> ChatClientFactory:
    def factory(credentials: LLMCredentials) -> ChatModel:
        return OpenCodeGoClient(
            base_url=credentials.chat_base_url,
            api_key=credentials.chat_api_key,
            timeout=settings.llm_timeout_seconds,
        )

    return factory


def build_tagging_client_factory(settings: Settings) -> Callable[[], ChatModel]:
    """Тегирование всегда на глобальном ключе, ключ Workspace не используется."""

    def factory() -> ChatModel:
        if not settings.opencode_go_api_key:
            raise LLMNotConfiguredError("Тегирование требует глобального OPENCODE_GO_API_KEY")
        return OpenCodeGoClient(
            base_url=settings.opencode_go_base_url,
            api_key=settings.opencode_go_api_key.get_secret_value(),
            timeout=settings.llm_timeout_seconds,
        )

    return factory


def get_embedder_factory() -> EmbedderFactory:
    return build_embedder_factory(get_settings())


def get_chat_client_factory() -> ChatClientFactory:
    return build_chat_client_factory(get_settings())


def get_tagging_client_factory() -> Callable[[], ChatModel]:
    return build_tagging_client_factory(get_settings())


EmbedderFactoryDep = Annotated[EmbedderFactory, Depends(get_embedder_factory)]
ChatClientFactoryDep = Annotated[ChatClientFactory, Depends(get_chat_client_factory)]
