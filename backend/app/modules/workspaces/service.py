"""Чтение Workspace, участников и приглашений."""

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.crypto import SecretCipher
from app.core.errors import NotFoundError
from app.core.security import hash_token
from app.modules.knowledge import repository as knowledge_repository
from app.modules.users.models import User
from app.modules.workspaces import repository
from app.modules.workspaces.models import Membership, Workspace
from app.modules.workspaces.schemas import (
    InvitePublic,
    InviteRead,
    LLMDefaultsRead,
    MemberItem,
    WorkspaceDetail,
    WorkspaceListItem,
)
from app.shared.enums import Role
from app.shared.llm.resolver import embedding_signature, resolve_embedding_endpoint
from app.shared.pagination import Page, PageParams, paginate
from app.shared.time import ensure_utc, utcnow


async def list_workspaces(
    session: AsyncSession, user: User, params: PageParams
) -> Page[WorkspaceListItem]:
    page: Page[Workspace] = await paginate(session, repository.workspaces_stmt(user=user), params)
    roles = (
        {workspace.id: Role.OWNER for workspace in page.items}
        if user.is_superadmin
        else await repository.get_roles_for_workspaces(
            session,
            user_id=user.id,
            workspace_ids=[workspace.id for workspace in page.items],
        )
    )
    return Page(
        items=[
            WorkspaceListItem(
                id=workspace.id,
                name=workspace.name,
                slug=workspace.slug,
                role=roles.get(workspace.id, Role.EDITOR),
                created_at=workspace.created_at,
            )
            for workspace in page.items
        ],
        total=page.total,
        page=page.page,
        page_size=page.page_size,
    )


def embedding_reindex_required(
    workspace: Workspace, config: Settings, *, has_indexed_documents: bool
) -> bool:
    """Индекс построен другой конфигурацией эмбеддингов: нужен полный reindex.

    Сравнивается сигнатура provider|base_url|model; размерность — только когда
    она известна (глобальная openai-модель без переопределений, EMBEDDING_DIM).
    Индекс без сигнатуры (до появления учёта) считается построенным на глобальных
    настройках.
    """
    if not has_indexed_documents:
        return False
    provider, base_url, model = resolve_embedding_endpoint(workspace, config)
    effective = embedding_signature(provider, base_url, model)
    stored = workspace.embedding_index_signature
    if stored is None:
        stored = embedding_signature(
            "openai", config.opencode_go_base_url, config.llm_embedding_model
        )
    if stored != effective:
        return True
    if workspace.embedding_index_dim is None:
        return False
    if provider == "openai" and model == config.llm_embedding_model:
        return workspace.embedding_index_dim != config.embedding_dim
    return False


async def workspace_detail(
    session: AsyncSession,
    workspace: Workspace,
    role: Role,
    cipher: SecretCipher,
    settings: Settings | None = None,
) -> WorkspaceDetail:
    config = settings or get_settings()
    indexed_count = await knowledge_repository.count_indexed_for_workspace(session, workspace.id)
    return WorkspaceDetail(
        id=workspace.id,
        name=workspace.name,
        slug=workspace.slug,
        role=role,
        llm_api_key_masked=cipher.masked(workspace.llm_api_key_encrypted),
        llm_chat_base_url=workspace.llm_chat_base_url,
        llm_chat_model=workspace.llm_chat_model,
        llm_chat_api_key_masked=cipher.masked(workspace.llm_chat_api_key_encrypted),
        llm_embedding_provider=workspace.llm_embedding_provider,
        llm_embedding_base_url=workspace.llm_embedding_base_url,
        llm_embedding_model=workspace.llm_embedding_model,
        llm_embedding_api_key_masked=cipher.masked(workspace.llm_embedding_api_key_encrypted),
        llm_defaults=LLMDefaultsRead(
            chat_base_url=config.llm_chat_base_url or config.opencode_go_base_url,
            chat_model=config.llm_chat_model,
            embedding_provider=config.llm_embedding_provider,
            embedding_base_url=config.llm_embedding_base_url or config.opencode_go_base_url,
            embedding_model=config.llm_embedding_model,
        ),
        embedding_index_model=workspace.embedding_index_model,
        embedding_index_dim=workspace.embedding_index_dim,
        embedding_reindex_required=embedding_reindex_required(
            workspace, config, has_indexed_documents=indexed_count > 0
        ),
        created_at=workspace.created_at,
        updated_at=workspace.updated_at,
    )


async def list_members(
    session: AsyncSession, workspace_id: UUID, params: PageParams
) -> Page[MemberItem]:
    page: Page[Membership] = await paginate(
        session, repository.memberships_stmt(workspace_id), params
    )
    users = await repository.get_users_by_ids(
        session, [membership.user_id for membership in page.items]
    )
    items = [
        MemberItem(
            user_id=membership.user_id,
            email=users[membership.user_id].email,
            full_name=users[membership.user_id].full_name,
            role=Role(membership.role),
            created_at=membership.created_at,
        )
        for membership in page.items
        if membership.user_id in users
    ]
    return Page(items=items, total=page.total, page=page.page, page_size=page.page_size)


async def list_pending_invites(
    session: AsyncSession, workspace_id: UUID, params: PageParams
) -> Page[InviteRead]:
    return await paginate(
        session,
        repository.pending_invites_stmt(workspace_id),
        params,
        converter=InviteRead,
    )


async def get_public_invite(session: AsyncSession, token: str) -> InvitePublic:
    """Публичная информация о приглашении по токену (экран принятия)."""
    invite = await repository.get_invite_by_token_hash(session, hash_token(token))
    if invite is None:
        raise NotFoundError("Приглашение не найдено")
    workspace = await session.get(Workspace, invite.workspace_id)
    if workspace is None:
        raise NotFoundError("Workspace не найден")
    if invite.accepted_at is not None:
        status = "accepted"
    elif ensure_utc(invite.expires_at) <= utcnow():
        status = "expired"
    else:
        status = "pending"
    return InvitePublic(
        workspace_name=workspace.name,
        email=invite.email,
        role=Role(invite.role),
        expires_at=invite.expires_at,
        status=status,
    )
