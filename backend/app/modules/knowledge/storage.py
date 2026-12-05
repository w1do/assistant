"""Хранение файлов документов в MEDIA_ROOT."""

from pathlib import Path
from uuid import UUID

MAX_DOCUMENT_BYTES = 20 * 1024 * 1024
DOCUMENTS_DIR = "documents"


def documents_directory(media_root: Path, workspace_id: UUID) -> Path:
    return media_root / DOCUMENTS_DIR / str(workspace_id)


def save_document_file(
    media_root: Path,
    *,
    workspace_id: UUID,
    document_id: UUID,
    extension: str,
    data: bytes,
) -> Path:
    directory = documents_directory(media_root, workspace_id)
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{document_id}.{extension}"
    path.write_bytes(data)
    return path


def delete_stored_file(path: Path) -> None:
    path.unlink(missing_ok=True)
