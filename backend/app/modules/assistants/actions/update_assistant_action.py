"""Изменение настроек ассистента, включая токен бота."""

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.crypto import SecretCipher, get_cipher
from app.modules.assistants.actions.create_assistant_action import (
    ensure_bot_token_available,
)
from app.modules.assistants.models import Assistant
from app.modules.telegram.deps import TelegramClientFactory
from app.modules.telegram.webhook import configure_webhook, remove_webhook
from app.shared.enums import WebhookStatus
from app.shared.unit_of_work import UnitOfWork

SIMPLE_FIELDS = (
    "name",
    "system_prompt",
    "tone",
    "language",
    "admin_ids",
    "api_enabled",
    "reactivation_enabled",
    "reactivation_days",
    "reactivation_text",
    "strict_mode",
    "topic_scope",
    "blocked_topics",
)

# Поля, которые очищаются явным null: тема ассистента и текст реактивации.
CLEARABLE_FIELDS = ("reactivation_text", "topic_scope")


class UpdateAssistantAction:
    def __init__(
        self,
        session: AsyncSession,
        *,
        settings: Settings | None = None,
        telegram_factory: TelegramClientFactory,
        cipher: SecretCipher | None = None,
    ) -> None:
        self._session = session
        self._settings = settings or get_settings()
        self._telegram_factory = telegram_factory
        self._cipher = cipher or get_cipher()

    async def handle(self, *, assistant: Assistant, changes: dict[str, Any]) -> Assistant:
        async with UnitOfWork(self._session):
            for field in SIMPLE_FIELDS:
                if field not in changes:
                    continue
                value = changes[field]
                if value is None and field not in CLEARABLE_FIELDS:
                    continue
                setattr(assistant, field, value)
            if "bot_token" in changes:
                await self._apply_token(assistant, changes["bot_token"])
            await self._session.flush()
        return assistant

    async def _apply_token(self, assistant: Assistant, raw_token: str | None) -> None:
        clean_token = (raw_token or "").strip()
        if not clean_token:
            if assistant.bot_token_encrypted:
                old_token = self._cipher.decrypt_or_none(assistant.bot_token_encrypted)
                if old_token:
                    await remove_webhook(self._telegram_factory(old_token), assistant)
            assistant.bot_token_encrypted = None
            assistant.bot_username = None
            assistant.telegram_bot_id = None
            assistant.is_active = False
            assistant.webhook_status = WebhookStatus.NONE
            assistant.webhook_error = None
            return

        client = self._telegram_factory(clean_token)
        bot_info = await client.get_me()
        await ensure_bot_token_available(
            self._session, bot_info.bot_id, exclude_assistant_id=assistant.id
        )
        assistant.bot_token_encrypted = self._cipher.encrypt(clean_token)
        assistant.bot_username = bot_info.username
        assistant.telegram_bot_id = bot_info.bot_id
        if assistant.is_active:
            await configure_webhook(client, assistant, self._settings)
        else:
            assistant.webhook_status = WebhookStatus.NONE
            assistant.webhook_error = None
