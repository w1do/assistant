"""Протокол векторного хранилища."""

from dataclasses import dataclass, field
from typing import Any, Protocol
from uuid import UUID


@dataclass(frozen=True)
class ChunkPoint:
    id: UUID
    vector: list[float]
    payload: dict[str, Any] = field(default_factory=dict)


class VectorStore(Protocol):
    async def ensure_collection(self, workspace_id: UUID, dim: int) -> None: ...

    async def upsert(self, workspace_id: UUID, points: list[ChunkPoint]) -> None: ...

    async def delete_document(self, workspace_id: UUID, document_id: UUID) -> None: ...

    async def delete_assistant(self, workspace_id: UUID, assistant_id: UUID) -> None: ...

    async def delete_collection(self, workspace_id: UUID) -> None: ...

    async def search(
        self,
        workspace_id: UUID,
        *,
        assistant_id: UUID,
        vector: list[float],
        limit: int = 5,
    ) -> list[dict[str, Any]]: ...
