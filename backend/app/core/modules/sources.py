"""Источники модулей: локальный каталог и закрытый GitLab.

Каталог — объединение локальных пакетов (`MODULES_LOCAL_DIR`) и проектов группы
GitLab (`MODULES_GITLAB_*`). Каждый проект группы — модуль: манифест лежит в корне
репозитория, версии — git-теги `vX.Y.Z`. Артефакт тега скачивается по PRIVATE-TOKEN,
распаковывается в кэш `<key>/<version>/` с защитой от path traversal.
"""

import hashlib
import hmac
import io
import logging
import re
import tarfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any
from urllib.parse import quote

import httpx

from app.core.config import Settings, get_settings
from app.core.errors import (
    ModuleAccessDeniedError,
    ModuleIncompatibleError,
    ModuleIntegrityError,
    ModuleNotAvailableError,
    ModuleSourceUnavailableError,
)
from app.core.modules.loader import discover_local_modules, modules_cache_dir
from app.core.modules.manifest import (
    MANIFEST_FILENAME,
    ModuleManifest,
    load_manifest,
    parse_manifest,
)
from app.shared.enums import ModuleSource

logger = logging.getLogger(__name__)

REQUEST_TIMEOUT_SECONDS = 30.0
TAG_PATTERN = re.compile(r"^v(\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?)$")
GITLAB_PAGE_SIZE = 100
ARCHIVE_SHA256_MARKER = ".archive_sha256"


@dataclass(frozen=True)
class CatalogEntry:
    """Модуль в каталоге источников: локальный пакет или проект GitLab."""

    key: str
    manifest: ModuleManifest
    source: ModuleSource
    root: Path | None = None
    project_id: int | None = None
    tag: str | None = None

    @property
    def available_version(self) -> str:
        return self.manifest.version


def gitlab_configured(settings: Settings | None = None) -> bool:
    """GitLab подключён, если заданы адрес, группа и ключ доступа."""
    settings = settings or get_settings()
    return bool(
        settings.modules_gitlab_url.strip()
        and settings.modules_gitlab_group.strip()
        and settings.modules_gitlab_token is not None
        and settings.modules_gitlab_token.get_secret_value().strip()
    )


def build_gitlab_client(settings: Settings | None = None) -> httpx.AsyncClient:
    """HTTP-клиент GitLab API с заголовком PRIVATE-TOKEN (ключ только на чтение)."""
    settings = settings or get_settings()
    token = ""
    if settings.modules_gitlab_token is not None:
        token = settings.modules_gitlab_token.get_secret_value()
    return httpx.AsyncClient(
        base_url=settings.modules_gitlab_url.strip().rstrip("/"),
        headers={"PRIVATE-TOKEN": token},
        timeout=httpx.Timeout(REQUEST_TIMEOUT_SECONDS),
    )


async def _get_json(
    client: httpx.AsyncClient, path: str, params: dict[str, Any] | None = None
) -> Any:
    response = await _request(client, path, params=params)
    try:
        return response.json()
    except ValueError as exc:
        raise ModuleSourceUnavailableError("GitLab вернул ответ, который не является JSON") from exc


async def _request(
    client: httpx.AsyncClient, path: str, params: dict[str, Any] | None = None
) -> httpx.Response:
    """GET к GitLab с понятными ошибками доступа и доступности."""
    try:
        response = await client.get(path, params=params)
    except httpx.HTTPError as exc:
        raise ModuleSourceUnavailableError(
            "Репозиторий модулей недоступен", details={"reason": str(exc)}
        ) from exc
    if response.status_code in {401, 403}:
        raise ModuleAccessDeniedError()
    if response.status_code == 404:
        raise ModuleNotAvailableError()
    if response.status_code >= 500:
        raise ModuleSourceUnavailableError(f"GitLab ответил ошибкой {response.status_code}")
    if response.status_code >= 400:
        raise ModuleSourceUnavailableError(f"GitLab отклонил запрос: {response.status_code}")
    return response


def latest_version(versions: list[str]) -> str:
    """Самая новая версия из списка версий semver (без префикса «v»)."""

    def key(value: str) -> tuple[int, int, int]:
        core = value.split("-", 1)[0].split("+", 1)[0]
        major, minor, patch = (int(part) for part in core.split(".")[:3])
        return major, minor, patch

    return max(versions, key=key)


def parse_tag(tag: str) -> str | None:
    """`v1.2.3` → `1.2.3`; теги другого формата модулями не считаются."""
    match = TAG_PATTERN.match(tag.strip())
    return match.group(1) if match else None


async def local_catalog(settings: Settings | None = None) -> list[CatalogEntry]:
    """Локальные пакеты из MODULES_LOCAL_DIR."""
    settings = settings or get_settings()
    entries: list[CatalogEntry] = []
    for key, root in discover_local_modules(settings).items():
        try:
            manifest = load_manifest(root, expected_key=key)
        except ModuleIncompatibleError as exc:
            logger.warning("Локальный модуль %s пропущен: %s", key, exc.message)
            continue
        entries.append(
            CatalogEntry(key=key, manifest=manifest, source=ModuleSource.LOCAL, root=root)
        )
    return entries


async def gitlab_catalog(
    settings: Settings | None = None, client: httpx.AsyncClient | None = None
) -> list[CatalogEntry]:
    """Проекты группы GitLab: последний тег `vX.Y.Z` и манифест из корня репозитория."""
    settings = settings or get_settings()
    if not gitlab_configured(settings):
        return []
    own_client = client is None
    client = client or build_gitlab_client(settings)
    try:
        projects = await _get_json(
            client,
            f"/api/v4/groups/{_quote(settings.modules_gitlab_group)}/projects",
            params={"per_page": GITLAB_PAGE_SIZE, "with_shared": "false", "archived": "false"},
        )
        entries: list[CatalogEntry] = []
        for project in projects if isinstance(projects, list) else []:
            project_id = project.get("id")
            if not isinstance(project_id, int):
                continue
            versions = await _project_tags(client, project_id)
            if not versions:
                continue
            version = latest_version(list(versions))
            tag = versions[version]
            raw_manifest = await _raw_manifest(client, project_id, tag)
            try:
                manifest = parse_manifest(raw_manifest)
            except ModuleIncompatibleError as exc:
                logger.warning("Модуль проекта %s пропущен: %s", project_id, exc.message)
                continue
            if manifest.version != version:
                raise ModuleIncompatibleError(
                    f"Версия манифеста «{manifest.version}» не совпадает с тегом «{version}» "
                    f"модуля «{manifest.key}»"
                )
            entries.append(
                CatalogEntry(
                    key=manifest.key,
                    manifest=manifest,
                    source=ModuleSource.GITLAB,
                    project_id=project_id,
                    tag=tag,
                )
            )
        return entries
    finally:
        if own_client:
            await client.aclose()


async def available_catalog(
    settings: Settings | None = None, client: httpx.AsyncClient | None = None
) -> list[CatalogEntry]:
    """Каталог целиком: локальные пакеты и проекты GitLab (при заданных ENV)."""
    settings = settings or get_settings()
    entries = await local_catalog(settings)
    if gitlab_configured(settings):
        entries.extend(await gitlab_catalog(settings, client))
    # Локальный пакет приоритетнее: он же используется для разработки модуля.
    unique: dict[str, CatalogEntry] = {}
    for entry in entries:
        unique.setdefault(entry.key, entry)
    return [unique[key] for key in sorted(unique)]


async def resolve_entry(
    key: str,
    *,
    version: str | None = None,
    settings: Settings | None = None,
    client: httpx.AsyncClient | None = None,
) -> CatalogEntry:
    """Находит модуль (и версию) в каталоге; иначе module_not_found."""
    settings = settings or get_settings()
    catalog = await available_catalog(settings, client)
    entry = next((item for item in catalog if item.key == key), None)
    if entry is None:
        raise ModuleNotAvailableError(f"Модуль «{key}» не найден в каталоге")
    if version is None or version == entry.manifest.version:
        return entry
    pid = entry.project_id
    if entry.source is ModuleSource.GITLAB and pid is not None:
        own_client = client is None
        client = client or build_gitlab_client(settings)
        try:
            versions = await _project_tags(client, pid)
            if version not in versions:
                raise ModuleNotAvailableError(
                    f"Версия {version} модуля «{key}» не найдена в репозитории"
                )
            tag = versions[version]
            raw_manifest = await _raw_manifest(client, pid, tag)
        finally:
            if own_client:
                await client.aclose()
        manifest = parse_manifest(raw_manifest, expected_key=key)
        if manifest.version != version:
            raise ModuleIncompatibleError(
                f"Версия манифеста «{manifest.version}» не совпадает с запрошенной «{version}»"
            )
        return CatalogEntry(
            key=key,
            manifest=manifest,
            source=ModuleSource.GITLAB,
            project_id=pid,
            tag=tag,
        )
    raise ModuleNotAvailableError(
        f"Локальный модуль «{key}» доступен только в версии {entry.manifest.version}"
    )


async def _project_tags(client: httpx.AsyncClient, project_id: int) -> dict[str, str]:
    """Версия → git-тег: только теги формата vX.Y.Z."""
    tags = await _get_json(
        client,
        f"/api/v4/projects/{project_id}/repository/tags",
        params={"per_page": GITLAB_PAGE_SIZE},
    )
    versions: dict[str, str] = {}
    for item in tags if isinstance(tags, list) else []:
        tag = item.get("name") if isinstance(item, dict) else None
        version = parse_tag(str(tag or ""))
        if version is not None:
            versions[version] = str(tag)
    return versions


async def _raw_manifest(client: httpx.AsyncClient, project_id: int, tag: str) -> dict[str, Any]:
    payload = await _get_json(
        client,
        f"/api/v4/projects/{project_id}/repository/files/{MANIFEST_FILENAME}/raw",
        params={"ref": tag},
    )
    return payload if isinstance(payload, dict) else {}


async def download_artifact(
    entry: CatalogEntry,
    *,
    settings: Settings | None = None,
    client: httpx.AsyncClient | None = None,
) -> Path:
    """Скачивает и распаковывает пакет модуля в кэш; возвращает корень пакета."""
    settings = settings or get_settings()
    if entry.source is ModuleSource.LOCAL:
        if entry.root is None:
            raise ModuleNotAvailableError(f"Локальный пакет модуля «{entry.key}» не найден")
        return entry.root
    if entry.project_id is None or entry.tag is None:
        raise ModuleNotAvailableError(f"Для модуля «{entry.key}» не определена версия GitLab")
    expected_sha256 = _expected_archive_sha256(settings, entry.key, entry.manifest.version)
    if expected_sha256 is None:
        raise ModuleIntegrityError(
            f"Для модуля «{entry.key}» версии {entry.manifest.version} не задан ожидаемый "
            "SHA-256 архива в MODULES_ARCHIVE_SHA256",
            details={"key": entry.key, "version": entry.manifest.version},
        )
    target = modules_cache_dir(settings) / entry.key / entry.manifest.version
    if (target / MANIFEST_FILENAME).is_file():
        cached_sha256 = _read_archive_sha256_marker(target)
        if cached_sha256 is not None and hmac.compare_digest(cached_sha256, expected_sha256):
            return target
        _remove_tree(target)
    own_client = client is None
    client = client or build_gitlab_client(settings)
    try:
        response = await _request(
            client,
            f"/api/v4/projects/{entry.project_id}/repository/archive.tar.gz",
            params={"sha": entry.tag},
        )
    finally:
        if own_client:
            await client.aclose()
    actual_sha256 = hashlib.sha256(response.content).hexdigest()
    if not hmac.compare_digest(actual_sha256, expected_sha256):
        raise ModuleIntegrityError(
            f"SHA-256 архива модуля «{entry.key}» версии {entry.manifest.version} "
            "не совпадает с ожидаемым",
            details={
                "key": entry.key,
                "version": entry.manifest.version,
                "expected_sha256": expected_sha256,
                "actual_sha256": actual_sha256,
            },
        )
    target.parent.mkdir(parents=True, exist_ok=True)
    staging = target.parent / f".{entry.manifest.version}.tmp"
    if staging.exists():
        _remove_tree(staging)
    try:
        _extract_archive(response.content, staging)
    except Exception:
        if staging.exists():
            _remove_tree(staging)
        raise
    if not (staging / MANIFEST_FILENAME).is_file():
        _remove_tree(staging)
        raise ModuleIncompatibleError(
            f"В архиве модуля «{entry.key}» нет {MANIFEST_FILENAME} в корне"
        )
    try:
        manifest = load_manifest(staging)
    except Exception:
        _remove_tree(staging)
        if target.exists():
            _remove_tree(target)
        raise
    # Манифест из архива обязан совпасть с тем, что отдал каталог.
    if manifest.key != entry.key or manifest.version != entry.manifest.version:
        _remove_tree(staging)
        if target.exists():
            _remove_tree(target)
        raise ModuleIntegrityError(
            f"Манифест архива модуля «{entry.key}» не соответствует ожидаемому: "
            f"«{manifest.key}» версии {manifest.version}",
            details={
                "key": entry.key,
                "version": entry.manifest.version,
                "manifest_key": manifest.key,
                "manifest_version": manifest.version,
            },
        )
    try:
        (staging / ARCHIVE_SHA256_MARKER).write_text(expected_sha256, encoding="utf-8")
        if target.exists():
            _remove_tree(target)
        staging.rename(target)
    except Exception:
        if staging.exists():
            _remove_tree(staging)
        raise
    return target


def _expected_archive_sha256(settings: Settings, key: str, version: str) -> str | None:
    """Ожидаемый SHA-256 архива модуля из настроек: запись key@version=<hex>."""
    prefix = f"{key}@{version}="
    for item in settings.modules_archive_sha256:
        if item.startswith(prefix):
            return item[len(prefix) :]
    return None


def _read_archive_sha256_marker(root: Path) -> str | None:
    """Проверенная SHA-256 распакованного архива из служебного маркера кэша."""
    marker = root / ARCHIVE_SHA256_MARKER
    if not marker.is_file():
        return None
    try:
        return marker.read_text(encoding="utf-8").strip().lower()
    except (OSError, UnicodeDecodeError):
        return None


def _extract_archive(payload: bytes, destination: Path) -> None:
    """Распаковка tar.gz с защитой от path traversal и ссылок наружу.

    Проект GitLab лежит в архиве одним каталогом `<project>-<sha>/` — он снимается.
    Члены с абсолютными путями, «..» и ссылками отклоняют установку целиком.
    """
    destination.mkdir(parents=True, exist_ok=True)
    try:
        archive = tarfile.open(fileobj=io.BytesIO(payload), mode="r:gz")
    except tarfile.TarError as exc:
        raise ModuleIncompatibleError("Артефакт модуля не является tar.gz") from exc
    with archive:
        for member in archive.getmembers():
            name = member.name
            parts = PurePosixPath(name).parts
            if (
                name.startswith("/")
                or "\\" in name
                or not parts
                or any(part in {"", ".", ".."} for part in parts)
                or len(parts) < 2
            ):
                raise ModuleIncompatibleError(f"Архив модуля содержит недопустимый путь «{name}»")
            if member.issym() or member.islnk():
                raise ModuleIncompatibleError(f"Архив модуля содержит ссылку «{name}»")
            target = destination / PurePosixPath(*parts[1:])
            if member.isdir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            if not member.isfile():
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            extracted = archive.extractfile(member)
            if extracted is None:
                continue
            target.write_bytes(extracted.read())


def _remove_tree(path: Path) -> None:
    for child in sorted(path.rglob("*"), reverse=True):
        if child.is_file():
            child.unlink()
        else:
            child.rmdir()
    path.rmdir()


def _quote(value: str) -> str:
    """Идентификатор группы в URL GitLab: полный путь кодируется целиком."""
    return quote(value.strip().strip("/"), safe="")
