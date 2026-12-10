"""Смена статуса заявки из панели."""

from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.leads.models import Lead
from app.shared.enums import LeadStatus
from app.shared.unit_of_work import UnitOfWork


class UpdateLeadStatusAction:
    """Записывает статус `new` / `done`; карточку в Telegram панель не правит."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def handle(self, *, lead: Lead, status: LeadStatus) -> Lead:
        async with UnitOfWork(self._session):
            lead.status = status
        return lead
