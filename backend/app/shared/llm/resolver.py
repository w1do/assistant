"""Резолвер LLM: настройки Workspace → глобальные ENV → доменная ошибка.

Чат и эмбеддинги могут жить на отдельных эндпоинтах; общий ключ Workspace
и глобальный ключ на чужой эндпоинт не отправляются. Тегирование и vision
всегда используют глобального провайдера.
"""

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
    # Эндпоинт и ключ только для чата: без переопределений совпадают с глобальными.
    chat_base_url: str
    chat_api_key: str
    # Эмбеддинги: провайдер, эндпоинт и ключ; для ollama ключ может быть пустым.
    embedding_provider: str
    embedding_base_url: str
    embedding_api_key: str
    embedding_num_ctx: int


def embedding_signature(provider: str, base_url: str, model: str) -> str:
    """Сигнатура индекса: смена провайдера, адреса или модели делает старый индекс несовместимым."""
    return f"{provider}|{base_url}|{model}"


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


def _resolve_chat(
    workspace: Workspace | None,
    config: Settings,
    cipher: SecretCipher,
    api_key: str,
) -> tuple[str, str]:
    workspace_url = (workspace.llm_chat_base_url or "").strip() if workspace is not None else ""
    if workspace_url:
        # Ключ чата Workspace, иначе общий ключ Workspace; глобальный ключ на чужой
        # эндпоинт не отправляется.
        key = ""
        if workspace is not None:
            key = (
                cipher.decrypt_or_none(workspace.llm_chat_api_key_encrypted)
                or cipher.decrypt_or_none(workspace.llm_api_key_encrypted)
                or ""
            )
        if not key:
            raise LLMNotConfiguredError(
                "LLM не настроен: задайте ключ чата Workspace или общий ключ Workspace"
            )
        return workspace_url, key
    if config.llm_chat_base_url:
        key = config.llm_chat_api_key.get_secret_value() if config.llm_chat_api_key else ""
        if not key:
            raise LLMNotConfiguredError(
                "LLM не настроен: задайте LLM_CHAT_API_KEY для отдельного чат-эндпоинта"
            )
        return config.llm_chat_base_url, key
    return config.opencode_go_base_url, api_key


def resolve_embedding_endpoint(
    workspace: Workspace | None, config: Settings
) -> tuple[str, str, str]:
    """Провайдер, адрес и модель эмбеддингов без ключей: не бросает ошибок конфигурации."""
    provider = (
        (
            (workspace.llm_embedding_provider if workspace is not None else None)
            or config.llm_embedding_provider
        )
        .strip()
        .lower()
    )
    workspace_url = (
        (workspace.llm_embedding_base_url or "").strip() if workspace is not None else ""
    )
    base_url = workspace_url or config.llm_embedding_base_url or config.opencode_go_base_url
    model = (
        workspace.llm_embedding_model if workspace is not None else None
    ) or config.llm_embedding_model
    return provider, base_url, model


def _resolve_embedding(
    workspace: Workspace | None,
    config: Settings,
    cipher: SecretCipher,
    api_key: str,
) -> tuple[str, str, str]:
    provider, base_url, _ = resolve_embedding_endpoint(workspace, config)
    workspace_url = (
        (workspace.llm_embedding_base_url or "").strip() if workspace is not None else ""
    )
    workspace_key = (
        cipher.decrypt_or_none(workspace.llm_embedding_api_key_encrypted) or ""
        if workspace is not None
        else ""
    )
    if workspace_key:
        return provider, base_url, workspace_key
    if workspace_url or config.llm_embedding_base_url:
        # Эндпоинт переопределён: общий ключ Workspace и глобальный ключ сюда не утекают.
        global_key = (
            config.llm_embedding_api_key.get_secret_value() if config.llm_embedding_api_key else ""
        )
        if global_key:
            return provider, base_url, global_key
        if provider == "ollama":
            return provider, base_url, ""
        raise LLMNotConfiguredError(
            "LLM не настроен: задайте LLM_EMBEDDING_API_KEY для отдельного эндпоинта эмбеддингов"
        )
    if provider == "ollama":
        # Ollama работает без Authorization; ключ не обязателен.
        return provider, base_url, ""
    return provider, base_url, api_key


def resolve_llm_credentials(
    workspace: Workspace | None, settings: Settings | None = None
) -> LLMCredentials:
    config = settings or get_settings()
    if not config.opencode_go_base_url:
        raise LLMNotConfiguredError("LLM не настроен: задайте OPENCODE_GO_BASE_URL и ключ доступа")
    api_key = resolve_llm_api_key(workspace, config)
    cipher = SecretCipher.from_settings(config)
    chat_base_url, chat_api_key = _resolve_chat(workspace, config, cipher, api_key)
    embedding_provider, embedding_base_url, embedding_api_key = _resolve_embedding(
        workspace, config, cipher, api_key
    )
    chat_model = (
        workspace.llm_chat_model if workspace is not None else None
    ) or config.llm_chat_model
    embedding_model = (
        workspace.llm_embedding_model if workspace is not None else None
    ) or config.llm_embedding_model
    return LLMCredentials(
        base_url=config.opencode_go_base_url,
        api_key=api_key,
        chat_model=chat_model,
        embedding_model=embedding_model,
        tagging_model=config.llm_tagging_model,
        embedding_dim=config.embedding_dim,
        chat_base_url=chat_base_url,
        chat_api_key=chat_api_key,
        embedding_provider=embedding_provider,
        embedding_base_url=embedding_base_url,
        embedding_api_key=embedding_api_key,
        embedding_num_ctx=config.llm_embedding_num_ctx,
    )
