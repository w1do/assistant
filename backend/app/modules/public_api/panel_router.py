"""Ключ API в карточке ассистента: генерация, отзыв и перевыпуск."""

from uuid import UUID

from fastapi import APIRouter, status

from app.core.rbac import SessionDep, WorkspaceAdmin
from app.modules.assistants.service import get_assistant_or_404
from app.modules.public_api import service
from app.modules.public_api.schemas import ApiKeyCreated, ApiKeyRead
from app.shared.responses import ErrorResponse

router = APIRouter(prefix="/api/v1/workspaces", tags=["assistant-api-keys"])


@router.get(
    "/{workspace_id}/assistants/{assistant_id}/api-keys",
    response_model=list[ApiKeyRead],
)
async def list_api_keys(
    access: WorkspaceAdmin, session: SessionDep, assistant_id: UUID
) -> list[ApiKeyRead]:
    assistant = await get_assistant_or_404(
        session, workspace_id=access.workspace.id, assistant_id=assistant_id
    )
    keys = await service.list_keys(session, assistant.id)
    return [service.key_read(api_key) for api_key in keys]


@router.post(
    "/{workspace_id}/assistants/{assistant_id}/api-keys",
    response_model=ApiKeyCreated,
    status_code=status.HTTP_201_CREATED,
    responses={
        409: {
            "model": ErrorResponse,
            "description": "У ассистента уже есть активный ключ: используйте перевыпуск",
        }
    },
)
async def create_api_key(
    access: WorkspaceAdmin, session: SessionDep, assistant_id: UUID
) -> ApiKeyCreated:
    """Значение ключа показывается один раз: в базе остаётся только хеш."""
    assistant = await get_assistant_or_404(
        session, workspace_id=access.workspace.id, assistant_id=assistant_id
    )
    api_key, value = await service.create_key(
        session, assistant=assistant, created_by_id=access.user.id
    )
    await session.commit()
    return service.key_read(api_key, value=value)


@router.post(
    "/{workspace_id}/assistants/{assistant_id}/api-keys/rotate",
    response_model=ApiKeyCreated,
    status_code=status.HTTP_201_CREATED,
)
async def rotate_api_key(
    access: WorkspaceAdmin, session: SessionDep, assistant_id: UUID
) -> ApiKeyCreated:
    assistant = await get_assistant_or_404(
        session, workspace_id=access.workspace.id, assistant_id=assistant_id
    )
    api_key, value = await service.rotate_key(
        session, assistant=assistant, created_by_id=access.user.id
    )
    await session.commit()
    return service.key_read(api_key, value=value)


@router.post(
    "/{workspace_id}/assistants/{assistant_id}/api-keys/{key_id}/revoke",
    response_model=ApiKeyRead,
)
async def revoke_api_key(
    access: WorkspaceAdmin, session: SessionDep, assistant_id: UUID, key_id: UUID
) -> ApiKeyRead:
    assistant = await get_assistant_or_404(
        session, workspace_id=access.workspace.id, assistant_id=assistant_id
    )
    api_key = await service.revoke_key(session, assistant=assistant, key_id=key_id)
    await session.commit()
    return service.key_read(api_key)
