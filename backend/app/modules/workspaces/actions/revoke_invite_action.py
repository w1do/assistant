"""Отзыв ожидающего приглашения."""

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import NotFoundError
from app.modules.workspaces import repository
from app.shared.unit_of_work import UnitOfWork


class RevokeInviteAction:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def handle(self, *, workspace_id: UUID, invite_id: UUID) -> None:
        invite = await repository.get_invite(
            self._session, workspace_id=workspace_id, invite_id=invite_id
        )
        if invite is None:
            raise NotFoundError("Приглашение не найдено")
        async with UnitOfWork(self._session):
            await repository.delete_invite(self._session, invite)
