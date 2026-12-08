"""Повторная доставка карточки заявки администраторам из панели."""

from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.assistants.models import Assistant
from app.modules.leads.delivery import DeliveryOutcome, deliver_lead
from app.modules.leads.models import Lead
from app.modules.telegram.deps import TelegramClientFactory
from app.shared.unit_of_work import UnitOfWork


class ResendLeadAction:
    """Отправляет карточку заново и обновляет `delivery_*` даже после решения."""

    def __init__(
        self,
        session: AsyncSession,
        *,
        factory: TelegramClientFactory | None = None,
    ) -> None:
        self._session = session
        self._factory = factory

    async def handle(self, *, assistant: Assistant, lead: Lead) -> DeliveryOutcome:
        async with UnitOfWork(self._session):
            return await deliver_lead(lead, assistant=assistant, factory=self._factory)
