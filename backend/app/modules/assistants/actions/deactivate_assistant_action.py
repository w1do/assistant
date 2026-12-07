"""Деактивация ассистента: снятие webhook и is_active=false."""

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.crypto import SecretCipher, get_cipher
from app.modules.assistants.models import Assistant
from app.modules.telegram.deps import TelegramClientFactory
from app.modules.telegram.webhook import remove_webhook
from app.shared.unit_of_work import UnitOfWork


class DeactivateAssistantAction:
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
        async with UnitOfWork(self._session):
            if token:
                await remove_webhook(self._telegram_factory(token), assistant)
            assistant.is_active = False
            # Деактивация выключает и публичный API: включается флагом api_enabled.
            assistant.api_enabled = False
            await self._session.flush()
        return assistant
