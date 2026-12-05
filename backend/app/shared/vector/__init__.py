"""Векторное хранилище: Qdrant в проде, фейк в тестах."""

from app.shared.vector.base import ChunkPoint, VectorStore
from app.shared.vector.qdrant_store import QdrantVectorStore

__all__ = ["ChunkPoint", "QdrantVectorStore", "VectorStore"]
