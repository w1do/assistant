"""Создание Workspace вместе с membership владельца."""

from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.users.models import User
from app.modules.workspaces import repository
from app.modules.workspaces.models import Workspace
from app.modules.workspaces.slug import unique_slug
from app.shared.enums import Role
from app.shared.unit_of_work import UnitOfWork


class CreateWorkspaceAction:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def handle(self, *, owner: User, name: str) -> Workspace:
        slug = await unique_slug(self._session, name)
        async with UnitOfWork(self._session):
            workspace = await repository.create_workspace(
                self._session,
                name=name,
                slug=slug,
                owner_id=owner.id,
            )
            await repository.add_membership(
                self._session,
                workspace_id=workspace.id,
                user_id=owner.id,
                role=Role.OWNER,
            )
        return workspace
