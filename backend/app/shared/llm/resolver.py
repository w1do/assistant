"""Резолвер ключа LLM: ключ Workspace → глобальный ключ → доменная ошибка."""

from dataclasses import dataclass

from app.core.config import Settings, get_settings
from app.core.crypto import SecretCipher
from app.core.errors import LLMNotConfiguredError
from app.modules.workspaces.models import Workspace


@dataclass(frozen=True)
class LLMCredentials:
    base_url: str
    api_key: str
    chat_model: str
    embedding_model: str
    tagging_model: str
    embedding_dim: int


def resolve_llm_api_key(workspace: Workspace | None, settings: Settings | None = None) -> str:
    config = settings or get_settings()
    if workspace is not None and workspace.llm_api_key_encrypted:
        workspace_key = SecretCipher.from_settings(config).decrypt_or_none(
            workspace.llm_api_key_encrypted
        )
        if workspace_key:
            return workspace_key
    if config.opencode_go_api_key:
        global_key = config.opencode_go_api_key.get_secret_value()
        if global_key:
            return global_key
    raise LLMNotConfiguredError()


def resolve_llm_credentials(
    workspace: Workspace | None, settings: Settings | None = None
) -> LLMCredentials:
    config = settings or get_settings()
    if not config.opencode_go_base_url:
        raise LLMNotConfiguredError("LLM не настроен: задайте OPENCODE_GO_BASE_URL и ключ доступа")
    return LLMCredentials(
        base_url=config.opencode_go_base_url,
        api_key=resolve_llm_api_key(workspace, config),
        chat_model=config.llm_chat_model,
        embedding_model=config.llm_embedding_model,
        tagging_model=config.llm_tagging_model,
        embedding_dim=config.embedding_dim,
    )
