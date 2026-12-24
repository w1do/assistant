"""HTTP-эндпоинты базы знаний."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, File, Response, UploadFile, status

from app.core.queue import JobQueue, get_job_queue
from app.core.rbac import SessionDep, WorkspaceAdmin, WorkspaceMember
from app.modules.assistants.service import get_assistant_or_404
from app.modules.knowledge import repository
from app.modules.knowledge.actions.delete_document_action import DeleteDocumentAction
from app.modules.knowledge.actions.reindex_document_action import ReindexDocumentAction
from app.modules.knowledge.actions.reindex_workspace_action import ReindexWorkspaceAction
from app.modules.knowledge.actions.update_external_knowledge_action import (
    UpdateExternalKnowledgeAction,
)
from app.modules.knowledge.actions.upload_documents_action import UploadDocumentsAction
from app.modules.knowledge.models import Document
from app.modules.knowledge.schemas import (
    DocumentRead,
    ExternalKnowledgeCheckRequest,
    ExternalKnowledgeCheckResult,
    ExternalKnowledgeSettingsRead,
    ExternalKnowledgeSettingsUpdate,
    KnowledgeReindexResult,
)
from app.modules.knowledge.service import (
    check_external_knowledge,
    document_read,
    external_knowledge_settings_read,
    get_document_or_404,
)
from app.shared.pagination import Page, PageParams, page_params, paginate
from app.shared.rag_search.deps import RagSearchClientDep
from app.shared.vector.base import VectorStore
from app.shared.vector.deps import get_vector_store

router = APIRouter(prefix="/api/v1/workspaces", tags=["knowledge"])

VectorStoreDep = Annotated[VectorStore, Depends(get_vector_store)]
JobQueueDep = Annotated[JobQueue, Depends(get_job_queue)]


@router.post(
    "/{workspace_id}/knowledge/reindex",
    response_model=KnowledgeReindexResult,
    status_code=status.HTTP_202_ACCEPTED,
)
async def reindex_workspace_knowledge(
    access: WorkspaceAdmin,
    session: SessionDep,
    queue: JobQueueDep,
    vector_store: VectorStoreDep,
) -> KnowledgeReindexResult:
    """Полная переиндексация БЗ Workspace: коллекция удаляется, документы индексируются заново."""
    queued = await ReindexWorkspaceAction(session, queue=queue, vector_store=vector_store).handle(
        workspace=access.workspace
    )
    return KnowledgeReindexResult(queued=queued)


@router.get(
    "/{workspace_id}/assistants/{assistant_id}/external-knowledge",
    response_model=ExternalKnowledgeSettingsRead,
)
async def get_external_knowledge(
    access: WorkspaceMember,
    session: SessionDep,
    assistant_id: UUID,
) -> ExternalKnowledgeSettingsRead:
    assistant = await get_assistant_or_404(
        session, workspace_id=access.workspace.id, assistant_id=assistant_id
    )
    return external_knowledge_settings_read(assistant)


@router.put(
    "/{workspace_id}/assistants/{assistant_id}/external-knowledge",
    response_model=ExternalKnowledgeSettingsRead,
)
async def update_external_knowledge(
    payload: ExternalKnowledgeSettingsUpdate,
    access: WorkspaceAdmin,
    session: SessionDep,
    assistant_id: UUID,
) -> ExternalKnowledgeSettingsRead:
    assistant = await get_assistant_or_404(
        session, workspace_id=access.workspace.id, assistant_id=assistant_id
    )
    assistant = await UpdateExternalKnowledgeAction(session).handle(
        assistant=assistant,
        payload=payload,
    )
    return external_knowledge_settings_read(assistant)


@router.post(
    "/{workspace_id}/assistants/{assistant_id}/external-knowledge/check",
    response_model=ExternalKnowledgeCheckResult,
)
async def check_external_knowledge_connection(
    access: WorkspaceMember,
    session: SessionDep,
    client: RagSearchClientDep,
    assistant_id: UUID,
    payload: ExternalKnowledgeCheckRequest | None = None,
) -> ExternalKnowledgeCheckResult:
    assistant = await get_assistant_or_404(
        session, workspace_id=access.workspace.id, assistant_id=assistant_id
    )
    return await check_external_knowledge(assistant, payload, client=client)


@router.get(
    "/{workspace_id}/assistants/{assistant_id}/documents",
    response_model=list[DocumentRead],
)
async def list_documents(
    access: WorkspaceMember,
    session: SessionDep,
    assistant_id: UUID,
    params: Annotated[PageParams, Depends(page_params)],
) -> list[DocumentRead]:
    await get_assistant_or_404(session, workspace_id=access.workspace.id, assistant_id=assistant_id)
    page: Page[Document] = await paginate(
        session,
        repository.documents_stmt(access.workspace.id, assistant_id),
        params,
    )
    return [document_read(document) for document in page.items]


@router.post(
    "/{workspace_id}/assistants/{assistant_id}/documents",
    response_model=list[DocumentRead],
    status_code=status.HTTP_201_CREATED,
)
async def upload_documents(
    access: WorkspaceMember,
    session: SessionDep,
    queue: JobQueueDep,
    assistant_id: UUID,
    files: Annotated[list[UploadFile], File(description="PDF, DOCX, TXT, MD, CSV, HTML")],
) -> list[DocumentRead]:
    assistant = await get_assistant_or_404(
        session, workspace_id=access.workspace.id, assistant_id=assistant_id
    )
    documents = await UploadDocumentsAction(session, queue=queue).handle(
        workspace=access.workspace,
        assistant=assistant,
        uploader=access.user,
        files=files,
    )
    return [document_read(document) for document in documents]


@router.get(
    "/{workspace_id}/assistants/{assistant_id}/documents/{document_id}",
    response_model=DocumentRead,
)
async def get_document(
    access: WorkspaceMember,
    session: SessionDep,
    assistant_id: UUID,
    document_id: UUID,
) -> DocumentRead:
    document = await get_document_or_404(
        session,
        workspace_id=access.workspace.id,
        assistant_id=assistant_id,
        document_id=document_id,
    )
    return document_read(document)


@router.delete(
    "/{workspace_id}/assistants/{assistant_id}/documents/{document_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def delete_document(
    access: WorkspaceMember,
    session: SessionDep,
    vector_store: VectorStoreDep,
    assistant_id: UUID,
    document_id: UUID,
) -> Response:
    document = await get_document_or_404(
        session,
        workspace_id=access.workspace.id,
        assistant_id=assistant_id,
        document_id=document_id,
    )
    await DeleteDocumentAction(session, vector_store=vector_store).handle(document=document)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/{workspace_id}/assistants/{assistant_id}/documents/{document_id}/reindex",
    response_model=DocumentRead,
    status_code=status.HTTP_202_ACCEPTED,
)
async def reindex_document(
    access: WorkspaceMember,
    session: SessionDep,
    queue: JobQueueDep,
    vector_store: VectorStoreDep,
    assistant_id: UUID,
    document_id: UUID,
) -> DocumentRead:
    document = await get_document_or_404(
        session,
        workspace_id=access.workspace.id,
        assistant_id=assistant_id,
        document_id=document_id,
    )
    document = await ReindexDocumentAction(session, queue=queue, vector_store=vector_store).handle(
        document=document
    )
    return document_read(document)
