"""Копия ассистента: только настройки и промпт, без токена и документов."""

from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.assistants import repository
from app.modules.assistants.models import Assistant
from app.shared.enums import WebhookStatus
from app.shared.unit_of_work import UnitOfWork


class DuplicateAssistantAction:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def handle(self, *, assistant: Assistant) -> Assistant:
        async with UnitOfWork(self._session):
            clone = await repository.create_assistant(
                self._session,
                workspace_id=assistant.workspace_id,
                name=f"{assistant.name} (копия)"[:255],
                system_prompt=assistant.system_prompt,
                tone=assistant.tone,
                language=assistant.language,
                admin_ids=list(assistant.admin_ids or []),
                reactivation_enabled=assistant.reactivation_enabled,
                reactivation_days=assistant.reactivation_days,
                reactivation_text=assistant.reactivation_text,
                strict_mode=assistant.strict_mode,
                topic_scope=assistant.topic_scope,
                blocked_topics=list(assistant.blocked_topics or []),
                is_active=False,
                webhook_status=WebhookStatus.NONE,
            )
        return clone
