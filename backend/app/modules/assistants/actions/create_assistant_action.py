"""Создание ассистента: проверка токена и регистрация webhook."""

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.crypto import SecretCipher, get_cipher
from app.core.errors import ConflictError
from app.modules.assistants import repository
from app.modules.assistants.models import Assistant
from app.modules.telegram.deps import TelegramClientFactory
from app.modules.telegram.webhook import configure_webhook
from app.modules.workspaces.models import Workspace
from app.shared.enums import AssistantLanguage, AssistantTone, WebhookStatus
from app.shared.unit_of_work import UnitOfWork


async def ensure_bot_token_available(
    session: AsyncSession, telegram_bot_id: int, *, exclude_assistant_id=None
) -> None:
    existing = await repository.get_by_telegram_bot_id(session, telegram_bot_id)
    if existing is not None and existing.id != exclude_assistant_id:
        raise ConflictError("Этот бот уже подключён к другому ассистенту")


class CreateAssistantAction:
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

    async def handle(
        self,
        *,
        workspace: Workspace,
        name: str,
        system_prompt: str = "",
        tone: AssistantTone = AssistantTone.NEUTRAL,
        language: AssistantLanguage = AssistantLanguage.AUTO,
        admin_ids: list[int] | None = None,
        bot_token: str | None = None,
        reactivation_enabled: bool = False,
        reactivation_days: int = 14,
        reactivation_text: str | None = None,
        strict_mode: bool = True,
        topic_scope: str | None = None,
        blocked_topics: list[str] | None = None,
    ) -> Assistant:
        clean_token = (bot_token or "").strip() or None
        async with UnitOfWork(self._session):
            assistant = await repository.create_assistant(
                self._session,
                workspace_id=workspace.id,
                name=name,
                system_prompt=system_prompt,
                tone=tone,
                language=language,
                admin_ids=admin_ids or [],
                reactivation_enabled=reactivation_enabled,
                reactivation_days=reactivation_days,
                reactivation_text=reactivation_text,
                strict_mode=strict_mode,
                topic_scope=topic_scope,
                blocked_topics=blocked_topics or [],
                is_active=False,
                webhook_status=WebhookStatus.NONE,
            )
            if clean_token:
                client = self._telegram_factory(clean_token)
                bot_info = await client.get_me()
                await ensure_bot_token_available(
                    self._session, bot_info.bot_id, exclude_assistant_id=assistant.id
                )
                assistant.bot_token_encrypted = self._cipher.encrypt(clean_token)
                assistant.bot_username = bot_info.username
                assistant.telegram_bot_id = bot_info.bot_id
                await configure_webhook(client, assistant, self._settings)
                assistant.is_active = assistant.webhook_status is WebhookStatus.OK
                await self._session.flush()
        return assistant
