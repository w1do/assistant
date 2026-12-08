"""Доступ к данным заявок: выборки, отбор дублей и запись."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import Select, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.leads.models import Lead
from app.shared.enums import LeadDeliveryStatus, LeadStatus


def leads_stmt(
    assistant_id: UUID,
    *,
    status: LeadStatus | None = None,
    delivery_status: LeadDeliveryStatus | None = None,
) -> Select[tuple[Lead]]:
    """Заявки ассистента, новые первыми, с отбором по решению и доставке."""
    stmt = select(Lead).where(Lead.assistant_id == assistant_id)
    if status is not None:
        stmt = stmt.where(Lead.status == status)
    if delivery_status is not None:
        stmt = stmt.where(Lead.delivery_status == delivery_status)
    return stmt.order_by(Lead.created_at.desc())


async def get_lead(session: AsyncSession, *, assistant_id: UUID, lead_id: UUID) -> Lead | None:
    return await session.scalar(
        select(Lead).where(Lead.id == lead_id, Lead.assistant_id == assistant_id)
    )


async def leads_since(
    session: AsyncSession,
    *,
    assistant_id: UUID,
    external_user_id: str,
    since: datetime,
) -> list[Lead]:
    """Недавние заявки того же пользователя бота: по ним ищется повтор обращения."""
    rows = await session.scalars(
        select(Lead)
        .where(
            Lead.assistant_id == assistant_id,
            Lead.external_user_id == external_user_id,
            Lead.created_at >= since,
        )
        .order_by(Lead.created_at.desc())
    )
    return list(rows.all())


def add_lead(session: AsyncSession, lead: Lead) -> Lead:
    session.add(lead)
    return lead
