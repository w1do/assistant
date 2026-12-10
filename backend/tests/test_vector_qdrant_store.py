"""Тесты QdrantVectorStore: пустой ключ Qdrant не уходит в клиент."""

from typing import Any
from unittest.mock import Mock

import pytest

from app.core.config import Settings
from app.shared.vector import qdrant_store


def _spy_client(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    """Подменяет AsyncQdrantClient и собирает аргументы его создания."""
    captured: list[dict[str, Any]] = []

    def fake_client(**kwargs: Any) -> Mock:
        captured.append(kwargs)
        return Mock()

    monkeypatch.setattr(qdrant_store, "AsyncQdrantClient", fake_client)
    return captured


@pytest.mark.parametrize("api_key", [None, "", "   "])
def test_empty_api_key_is_not_sent(monkeypatch: pytest.MonkeyPatch, api_key: str | None) -> None:
    """Без ключа (и с пустой строкой) клиент создаётся без `api_key`."""
    captured = _spy_client(monkeypatch)

    qdrant_store.QdrantVectorStore(
        Settings(qdrant_url="http://qdrant:6333", qdrant_api_key=api_key)
    )

    assert captured[0]["url"] == "http://qdrant:6333"
    assert captured[0]["api_key"] is None


def test_api_key_is_passed(monkeypatch: pytest.MonkeyPatch) -> None:
    """Непустой ключ передаётся клиенту без изменений."""
    captured = _spy_client(monkeypatch)

    qdrant_store.QdrantVectorStore(
        Settings(qdrant_url="http://qdrant:6333", qdrant_api_key="secret-qdrant-key")
    )

    assert captured[0]["api_key"] == "secret-qdrant-key"
