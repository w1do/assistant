"""Активация ассистента: getMe, setWebhook, is_active."""

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.crypto import SecretCipher, get_cipher
from app.core.errors import BadRequestError
from app.modules.assistants.actions.create_assistant_action import (
    ensure_bot_token_available,
)
from app.modules.assistants.models import Assistant
from app.modules.telegram.deps import TelegramClientFactory
from app.modules.telegram.webhook import configure_webhook
from app.shared.enums import WebhookStatus
from app.shared.unit_of_work import UnitOfWork


class ActivateAssistantAction:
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

    async def handle(self, *, assistant: Assistant) -> Assistant:
        token = self._cipher.decrypt_or_none(assistant.bot_token_encrypted)
        if not token:
            raise BadRequestError("Сначала задайте токен бота")
        client = self._telegram_factory(token)
        bot_info = await client.get_me()
        await ensure_bot_token_available(
            self._session, bot_info.bot_id, exclude_assistant_id=assistant.id
        )
        async with UnitOfWork(self._session):
            assistant.bot_username = bot_info.username
            assistant.telegram_bot_id = bot_info.bot_id
            await configure_webhook(client, assistant, self._settings)
            assistant.is_active = assistant.webhook_status is WebhookStatus.OK
            await self._session.flush()
        return assistant
