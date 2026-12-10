"""Чтение заявок панели.

Кнопок в карточке администратора больше нет: заявка информационная, статус
(`new` / `done`) меняется в панели.
"""

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import NotFoundError
from app.modules.leads import repository
from app.modules.leads.models import Lead


async def get_lead_or_404(session: AsyncSession, *, assistant_id: UUID, lead_id: UUID) -> Lead:
    lead = await repository.get_lead(session, assistant_id=assistant_id, lead_id=lead_id)
    if lead is None:
        raise NotFoundError("Заявка не найдена")
    return lead
