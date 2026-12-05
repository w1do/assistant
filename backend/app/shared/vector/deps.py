"""FastAPI-зависимости LLM и векторного хранилища."""

from functools import lru_cache
from typing import Annotated

from fastapi import Depends

from app.core.config import get_settings
from app.shared.vector.base import VectorStore
from app.shared.vector.qdrant_store import QdrantVectorStore


@lru_cache
def _qdrant_store() -> QdrantVectorStore:
    return QdrantVectorStore(get_settings())


def get_vector_store() -> VectorStore:
    return _qdrant_store()


async def close_vector_store() -> None:
    if _qdrant_store.cache_info().currsize:
        await _qdrant_store().close()
        _qdrant_store.cache_clear()


VectorStoreDep = Annotated[VectorStore, Depends(get_vector_store)]
