"""LLM-тегирование пользователей бота: всегда на глобальном ключе."""

from app.core.config import Settings, get_settings
from app.core.errors import LLMNotConfiguredError
from app.shared.llm.client import OpenCodeGoClient

TAGGING_PROMPT = (
    "Определи 3–5 коротких тегов (через запятую) для пользователя по его сообщению. "
    "Отвечай только тегами на русском языке."
)


def global_api_key(settings: Settings | None = None) -> str:
    config = settings or get_settings()
    if not config.opencode_go_api_key:
        raise LLMNotConfiguredError("Тегирование требует глобального OPENCODE_GO_API_KEY")
    key = config.opencode_go_api_key.get_secret_value()
    if not key:
        raise LLMNotConfiguredError("Тегирование требует глобального OPENCODE_GO_API_KEY")
    return key


async def tag_text(
    text: str,
    *,
    settings: Settings | None = None,
    client: OpenCodeGoClient | None = None,
) -> list[str]:
    """Теги пользователя бота: всегда глобальный ключ, не ключ Workspace."""
    config = settings or get_settings()
    llm_client = client or OpenCodeGoClient(
        base_url=config.opencode_go_base_url,
        api_key=global_api_key(config),
        timeout=config.llm_timeout_seconds,
    )
    answer = await llm_client.chat(
        [
            {"role": "system", "content": TAGGING_PROMPT},
            {"role": "user", "content": text},
        ],
        model=config.llm_tagging_model,
    )
    return [tag.strip() for tag in answer.split(",") if tag.strip()]
