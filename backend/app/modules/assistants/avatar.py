"""Аватары ассистентов: проверка сигнатуры, сохранение в MEDIA_ROOT."""

from pathlib import Path
from uuid import UUID, uuid4

from app.core.errors import FileCorruptedError, UnsupportedFileError

MAX_AVATAR_BYTES = 2 * 1024 * 1024
AVATAR_PREFIX = "/media/avatars"


def detect_image_extension(data: bytes) -> str | None:
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if data.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    return None


def save_avatar(media_root: Path, assistant_id: UUID, data: bytes) -> str:
    if not data:
        raise FileCorruptedError("Файл аватара пустой")
    extension = detect_image_extension(data)
    if extension is None:
        raise UnsupportedFileError("Поддерживаются аватары PNG, JPEG и WebP")
    directory = media_root / "avatars" / str(assistant_id)
    directory.mkdir(parents=True, exist_ok=True)
    filename = f"{uuid4().hex}.{extension}"
    (directory / filename).write_bytes(data)
    return f"{AVATAR_PREFIX}/{assistant_id}/{filename}"


def delete_avatar(media_root: Path, avatar_url: str | None) -> None:
    """Удаляет файл аватара, если он лежит внутри MEDIA_ROOT/avatars."""
    if not avatar_url or not avatar_url.startswith(f"{AVATAR_PREFIX}/"):
        return
    relative = avatar_url.removeprefix("/media/")
    candidate = (media_root / relative).resolve()
    avatars_root = (media_root / "avatars").resolve()
    if not str(candidate).startswith(str(avatars_root)):
        return
    candidate.unlink(missing_ok=True)


def delete_avatar_directory(media_root: Path, assistant_id: UUID) -> None:
    """Удаляет все загруженные аватары ассистента при удалении Workspace."""
    import shutil

    directory = (media_root / "avatars" / str(assistant_id)).resolve()
    avatars_root = (media_root / "avatars").resolve()
    if not str(directory).startswith(str(avatars_root)):
        return
    shutil.rmtree(directory, ignore_errors=True)
