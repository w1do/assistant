"""Индексация документа: парсинг, чанкинг, эмбеддинги и запись в Qdrant."""

import asyncio
import logging
from collections.abc import Callable
from pathlib import Path
from uuid import NAMESPACE_URL, UUID, uuid5

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.errors import AppError, FileCorruptedError, LLMProviderError
from app.modules.knowledge.chunking import chunk_pages
from app.modules.knowledge.models import Document
from app.modules.knowledge.parsers import ParserError, parse_document
from app.modules.workspaces.models import Workspace
from app.shared.enums import DocumentStatus
from app.shared.llm.base import Embedder
from app.shared.llm.resolver import LLMCredentials, embedding_signature, resolve_llm_credentials
from app.shared.vector.base import ChunkPoint, VectorStore

logger = logging.getLogger(__name__)

EMBEDDING_BATCH_SIZE = 32


def _safe_error_message(exc: Exception) -> str:
    if isinstance(exc, AppError):
        return exc.message
    if isinstance(exc, ParserError):
        return str(exc)
    if isinstance(exc, FileNotFoundError):
        return "Файл документа не найден"
    logger.exception("Ошибка индексации документа: %s", type(exc).__name__)
    return "Не удалось обработать документ"


async def _set_state(
    session: AsyncSession,
    document: Document,
    *,
    status: DocumentStatus,
    progress: int,
    chunks_count: int | None = None,
    error_message: str | None = None,
) -> None:
    document.status = status
    document.progress = progress
    document.error_message = error_message
    if chunks_count is not None:
        document.chunks_count = chunks_count
    await session.commit()


async def index_document(
    session: AsyncSession,
    document: Document,
    *,
    embedder_factory: Callable[[LLMCredentials], Embedder],
    vector_store: VectorStore,
    settings: Settings | None = None,
) -> None:
    """Индексирует документ, обновляя статус и прогресс; при ошибке помечает документ."""
    config = settings or get_settings()
    await _set_state(session, document, status=DocumentStatus.PROCESSING, progress=5)
    try:
        pages = await asyncio.to_thread(parse_document, Path(document.storage_path), document.ext)
        chunks = chunk_pages(pages)
        if not chunks:
            raise FileCorruptedError("Не удалось выделить текст для индексации")
        await _set_state(session, document, status=DocumentStatus.PROCESSING, progress=30)

        workspace = await session.get(Workspace, document.workspace_id)
        credentials = resolve_llm_credentials(workspace, config)
        embedder = embedder_factory(credentials)

        vectors: list[list[float]] = []
        total = len(chunks)
        for start in range(0, total, EMBEDDING_BATCH_SIZE):
            batch = chunks[start : start + EMBEDDING_BATCH_SIZE]
            vectors.extend(await embedder.embed_texts([chunk.text for chunk in batch]))
            done = min(start + len(batch), total)
            await _set_state(
                session,
                document,
                status=DocumentStatus.PROCESSING,
                progress=30 + int(50 * done / total),
            )
        if len(vectors) != len(chunks):
            raise LLMProviderError("LLM-провайдер вернул неверное число векторов")

        await vector_store.ensure_collection(document.workspace_id, len(vectors[0]))
        uploaded_at = document.created_at.isoformat()
        points = [
            ChunkPoint(
                id=uuid5(NAMESPACE_URL, f"{document.id}:{chunk.index}"),
                vector=vector,
                payload={
                    "assistant_id": str(document.assistant_id),
                    "workspace_id": str(document.workspace_id),
                    "document_id": str(document.id),
                    "filename": document.filename,
                    "file_type": document.ext,
                    "uploaded_at": uploaded_at,
                    "page": chunk.page,
                    "chunk_index": chunk.index,
                    "text": chunk.text,
                },
            )
            for chunk, vector in zip(chunks, vectors, strict=True)
        ]
        await vector_store.upsert(document.workspace_id, points)
        if workspace is not None:
            # Чем реально построен индекс: смена конфигурации эмбеддингов потребует reindex.
            workspace.embedding_index_signature = embedding_signature(
                credentials.embedding_provider,
                credentials.embedding_base_url,
                credentials.embedding_model,
            )
            workspace.embedding_index_model = credentials.embedding_model
            workspace.embedding_index_dim = len(vectors[0])
        await _set_state(
            session,
            document,
            status=DocumentStatus.READY,
            progress=100,
            chunks_count=len(chunks),
            error_message=None,
        )
    except Exception as exc:
        await _set_state(
            session,
            document,
            status=DocumentStatus.ERROR,
            progress=0,
            error_message=_safe_error_message(exc),
        )
        raise


def document_point_id(document_id: UUID, chunk_index: int) -> UUID:
    return uuid5(NAMESPACE_URL, f"{document_id}:{chunk_index}")
