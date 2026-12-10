"""Асинхронное хранилище чанков в Qdrant: коллекция на Workspace."""

import asyncio
from typing import Any
from uuid import UUID

from qdrant_client import AsyncQdrantClient
from qdrant_client import models as qmodels

from app.core.config import Settings, get_settings
from app.shared.vector.base import ChunkPoint


def collection_name(workspace_id: UUID) -> str:
    return f"ws_{workspace_id}"


class QdrantVectorStore:
    """Одна коллекция на Workspace, изоляция — фильтром по assistant_id."""

    def __init__(self, settings: Settings | None = None) -> None:
        config = settings or get_settings()
        # Ключ опционален: пустое значение (локальный Qdrant, стек без авторизации)
        # не превращаем в заголовок `api-key` — Qdrant отвечает на него 401.
        api_key = config.qdrant_api_key.get_secret_value().strip() if config.qdrant_api_key else ""
        self._client = AsyncQdrantClient(
            url=config.qdrant_url,
            api_key=api_key or None,
        )
        self._ready_collections: set[str] = set()
        self._lock = asyncio.Lock()

    async def close(self) -> None:
        await self._client.close()

    async def _ensure(self, workspace_id: UUID, dim: int) -> str:
        name = collection_name(workspace_id)
        if name in self._ready_collections:
            return name
        async with self._lock:
            if name in self._ready_collections:
                return name
            if not await self._client.collection_exists(name):
                await self._client.create_collection(
                    collection_name=name,
                    vectors_config=qmodels.VectorParams(size=dim, distance=qmodels.Distance.COSINE),
                )
                for field in ("assistant_id", "document_id"):
                    await self._client.create_payload_index(
                        collection_name=name,
                        field_name=field,
                        field_schema=qmodels.PayloadSchemaType.KEYWORD,
                    )
            self._ready_collections.add(name)
        return name

    async def ensure_collection(self, workspace_id: UUID, dim: int) -> None:
        await self._ensure(workspace_id, dim)

    async def upsert(self, workspace_id: UUID, points: list[ChunkPoint]) -> None:
        if not points:
            return
        dim = len(points[0].vector)
        name = await self._ensure(workspace_id, dim)
        await self._client.upsert(
            collection_name=name,
            points=[
                qmodels.PointStruct(id=str(point.id), vector=point.vector, payload=point.payload)
                for point in points
            ],
        )

    async def delete_document(self, workspace_id: UUID, document_id: UUID) -> None:
        await self._delete_by(workspace_id, "document_id", document_id)

    async def delete_assistant(self, workspace_id: UUID, assistant_id: UUID) -> None:
        await self._delete_by(workspace_id, "assistant_id", assistant_id)

    async def delete_collection(self, workspace_id: UUID) -> None:
        name = collection_name(workspace_id)
        self._ready_collections.discard(name)
        if await self._client.collection_exists(name):
            await self._client.delete_collection(name)

    async def _delete_by(self, workspace_id: UUID, key: str, value: UUID) -> None:
        name = collection_name(workspace_id)
        if not await self._client.collection_exists(name):
            return
        await self._client.delete(
            collection_name=name,
            points_selector=qmodels.FilterSelector(
                filter=qmodels.Filter(
                    must=[
                        qmodels.FieldCondition(key=key, match=qmodels.MatchValue(value=str(value)))
                    ]
                )
            ),
            wait=True,
        )

    async def search(
        self,
        workspace_id: UUID,
        *,
        assistant_id: UUID,
        vector: list[float],
        limit: int = 5,
    ) -> list[dict[str, Any]]:
        name = collection_name(workspace_id)
        if not await self._client.collection_exists(name):
            return []
        result = await self._client.query_points(
            collection_name=name,
            query=vector,
            query_filter=qmodels.Filter(
                must=[
                    qmodels.FieldCondition(
                        key="assistant_id", match=qmodels.MatchValue(value=str(assistant_id))
                    )
                ]
            ),
            limit=limit,
            with_payload=True,
        )
        return [{"score": point.score, "payload": point.payload or {}} for point in result.points]
