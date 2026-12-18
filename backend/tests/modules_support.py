"""Помощники тестов модульной системы: окружение, пакеты и мок GitLab."""

import gzip
import hashlib
import io
import json
import tarfile
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import httpx
import pytest
import pytest_asyncio
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.core.config import get_settings
from app.core.crypto import get_cipher
from app.core.db import Base, get_session
from app.core.modules import loader
from app.core.modules.models import AssistantModule, InstalledModule
from app.core.modules.registry import module_store
from app.main import create_app
from app.modules.assistants.models import Assistant
from app.modules.users.models import User
from app.modules.workspaces.models import Membership, Workspace
from app.shared.enums import ModuleSource, ModuleStatus, Role
from tests.conftest import create_assistant, create_workspace, register_and_login

FIXTURES_DIR = Path(__file__).parent / "fixtures" / "modules"
DEMO_DIR = FIXTURES_DIR / "demo"
DEMO_KEY = "demo"
GITLAB_TOKEN = "gitlab-read-token"
GITLAB_GROUP = "mods"


def configure_modules(
    monkeypatch,
    tmp_path: Path,
    *,
    local_dir: Path | None = None,
    database_url: str | None = None,
    gitlab: bool = False,
    gitlab_token: str | None = None,
    archive_sha256: str | None = None,
) -> None:
    """Окружение модулей: локальный каталог, кэш, база и (опционально) GitLab."""
    local_modules = FIXTURES_DIR if local_dir is None else local_dir
    monkeypatch.setenv("MODULES_LOCAL_DIR", str(local_modules))
    monkeypatch.setenv("MODULES_CACHE_DIR", str(tmp_path / "modules-cache"))
    monkeypatch.setenv("MODULES_GITLAB_URL", "https://gitlab.test" if gitlab else "")
    monkeypatch.setenv("MODULES_GITLAB_TOKEN", (gitlab_token or GITLAB_TOKEN) if gitlab else "")
    monkeypatch.setenv("MODULES_GITLAB_GROUP", GITLAB_GROUP if gitlab else "")
    if archive_sha256 is None:
        archive_sha256 = (
            ",".join(
                f"{entry}={digest}" for entry, digest in FakeGitLab().archive_checksums().items()
            )
            if gitlab
            else ""
        )
    monkeypatch.setenv("MODULES_ARCHIVE_SHA256", archive_sha256)
    monkeypatch.setenv(
        "DATABASE_URL",
        database_url or f"sqlite+aiosqlite:///{tmp_path / 'modules.sqlite3'}",
    )
    get_settings.cache_clear()


@pytest.fixture(name="modules_env")
def modules_env_fixture(media_root, monkeypatch, tmp_path, request) -> Path:
    """Автономное окружение модулей на тест: чистый реестр и свои каталоги.

    Параметризуется через `@pytest.mark.parametrize("modules_env", [...], indirect=True)`:
    `gitlab`, `gitlab_token`, `local_dir`, `database_url`.
    """
    options = getattr(request, "param", None) or {}
    module_store.reset()
    configure_modules(
        monkeypatch,
        tmp_path,
        local_dir=options.get("local_dir"),
        database_url=options.get("database_url"),
        gitlab=options.get("gitlab", False),
        gitlab_token=options.get("gitlab_token"),
        archive_sha256=options.get("archive_sha256"),
    )
    yield tmp_path
    module_store.reset()
    get_settings.cache_clear()


@pytest_asyncio.fixture(name="modules_db")
async def modules_db_fixture(
    modules_env: Path,
) -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    """SQLite в памяти после загрузки демо-модуля: create_all видит его модели."""
    loader.ensure_modules_loaded()
    engine = create_async_engine(
        "sqlite+aiosqlite://",
        poolclass=StaticPool,
        connect_args={"check_same_thread": False},
    )
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    yield factory
    await engine.dispose()


@pytest_asyncio.fixture(name="modules_app")
async def modules_app_fixture(
    modules_db: async_sessionmaker[AsyncSession],
) -> AsyncIterator[FastAPI]:
    application = create_app()

    async def override_get_session() -> AsyncIterator[AsyncSession]:
        async with modules_db() as session:
            yield session

    application.dependency_overrides[get_session] = override_get_session
    yield application


@pytest_asyncio.fixture(name="modules_client")
async def modules_client_fixture(
    modules_app: FastAPI,
    modules_db: async_sessionmaker[AsyncSession],
) -> AsyncIterator[AsyncClient]:
    transport = ASGITransport(app=modules_app)
    async with AsyncClient(transport=transport, base_url="http://test") as http_client:
        http_client.session_factory = modules_db
        yield http_client


async def owner_session(client: AsyncClient, email: str = "owner@example.com") -> dict[str, Any]:
    """Владелец проекта: первый зарегистрированный пользователь — super-admin."""
    return await register_and_login(client, email=email)


async def make_workspace(client: AsyncClient, token: str, name: str = "Проект модулей") -> dict:
    return await create_workspace(client, token, name)


async def make_assistant(
    client: AsyncClient,
    token: str,
    workspace_id: str,
    *,
    name: str = "Ассистент модулей",
    bot_token: str | None = None,
) -> dict:
    return await create_assistant(client, token, workspace_id, name=name, bot_token=bot_token)


async def install_module_row(
    session_factory: async_sessionmaker[AsyncSession],
    workspace_id: str | UUID,
    *,
    key: str = DEMO_KEY,
    version: str = "1.0.0",
    status: ModuleStatus = ModuleStatus.INSTALLED,
    source: ModuleSource = ModuleSource.LOCAL,
) -> None:
    async with session_factory() as session:
        session.add(
            InstalledModule(
                workspace_id=UUID(str(workspace_id)),
                module_key=key,
                version=version,
                status=status,
                source=source,
            )
        )
        await session.commit()


async def assistant_module_row(
    session_factory: async_sessionmaker[AsyncSession],
    assistant_id: str | UUID,
    *,
    key: str = DEMO_KEY,
    enabled: bool = True,
    settings: dict | None = None,
) -> None:
    async with session_factory() as session:
        session.add(
            AssistantModule(
                assistant_id=UUID(str(assistant_id)),
                module_key=key,
                enabled=enabled,
                settings=settings or {},
            )
        )
        await session.commit()


async def add_membership(
    session_factory: async_sessionmaker[AsyncSession],
    workspace_id: str | UUID,
    user_id: str | UUID,
    role: Role,
) -> None:
    async with session_factory() as session:
        session.add(
            Membership(
                workspace_id=UUID(str(workspace_id)),
                user_id=UUID(str(user_id)),
                role=role,
            )
        )
        await session.commit()


async def make_account_rows(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    bot_token: str = "123456:VALID_TEST_TOKEN",
) -> tuple[UUID, UUID]:
    """Проект и ассистент напрямую в БД: минимум для guard- и callback-тестов."""
    async with session_factory() as session:
        user = User(
            email=f"owner-{uuid4().hex[:8]}@example.com",
            password_hash="hash",
            full_name="Владелец",
            is_superadmin=True,
            is_email_confirmed=True,
        )
        session.add(user)
        await session.flush()
        workspace = Workspace(
            name="Проект модулей", slug=f"ws-{uuid4().hex[:10]}", owner_id=user.id
        )
        session.add(workspace)
        await session.flush()
        assistant = Assistant(
            workspace_id=workspace.id,
            name="Ассистент модулей",
            bot_token_encrypted=get_cipher().encrypt(bot_token),
            is_active=True,
        )
        session.add(assistant)
        await session.commit()
        return workspace.id, assistant.id


def demo_manifest(version: str = "1.0.0", **overrides: Any) -> dict[str, Any]:
    manifest = json.loads((DEMO_DIR / "manifest.json").read_text(encoding="utf-8"))
    manifest["version"] = version
    manifest.update(overrides)
    return manifest


def write_module_package(
    root: Path,
    *,
    key: str,
    version: str = "1.0.0",
    core_api: int = 1,
) -> Path:
    """Минимальный пакет модуля на диске: манифест и пустой register."""
    package = root / key
    package.mkdir(parents=True, exist_ok=True)
    (package / "manifest.json").write_text(
        json.dumps(
            {
                "key": key,
                "name": key,
                "description": "",
                "version": version,
                "core_api": core_api,
                "backend": "module.py",
                "scenario_nodes": [],
            }
        ),
        encoding="utf-8",
    )
    (package / "module.py").write_text(
        "def register(registry):\n    return None\n", encoding="utf-8"
    )
    return package


def _archive_member(archive: tarfile.TarFile, name: str, payload: bytes) -> None:
    info = tarfile.TarInfo(name)
    info.size = len(payload)
    info.mtime = 0
    archive.addfile(info, io.BytesIO(payload))


def build_archive(
    version: str = "1.0.0",
    *,
    prefix: str = "demo-abc123",
    extra_paths: list[str] | None = None,
    manifest: dict[str, Any] | None = None,
) -> bytes:
    """tar.gz с пакетом демо-модуля в раскладке GitLab: `<project>-<sha>/...`."""
    files = {
        "manifest.json": json.dumps(manifest or demo_manifest(version)).encode(),
        "module.py": (DEMO_DIR / "module.py").read_bytes(),
        "models.py": (DEMO_DIR / "models.py").read_bytes(),
        "routes.py": (DEMO_DIR / "routes.py").read_bytes(),
        "migrations/env.py": (DEMO_DIR / "migrations" / "env.py").read_bytes(),
        "migrations/versions/0001_demo_items.py": (
            DEMO_DIR / "migrations" / "versions" / "0001_demo_items.py"
        ).read_bytes(),
    }
    buffer = io.BytesIO()
    with gzip.GzipFile(fileobj=buffer, mode="wb", mtime=0) as compressed:
        with tarfile.open(fileobj=compressed, mode="w") as archive:
            for name, payload in files.items():
                _archive_member(archive, f"{prefix}/{name}", payload)
            for path in extra_paths or []:
                _archive_member(archive, path, b"escape")
    return buffer.getvalue()


def archive_sha256(payload: bytes) -> str:
    """SHA-256 архива модуля в hex."""
    return hashlib.sha256(payload).hexdigest()


@dataclass
class FakeGitLab:
    """Мок GitLab API на httpx.MockTransport: группа, теги, манифест и архив."""

    versions: dict[str, str] = field(default_factory=lambda: {"1.0.0": "v1.0.0", "1.1.0": "v1.1.0"})
    project_id: int = 7
    token: str = GITLAB_TOKEN
    group: str = GITLAB_GROUP
    archive: bytes | None = None
    status: int = 200
    network_error: bool = False
    manifests: dict[str, dict[str, Any]] = field(default_factory=dict)
    calls: list[str] = field(default_factory=list)
    archives: dict[str, bytes] = field(default_factory=dict, init=False, repr=False)

    def __post_init__(self) -> None:
        for version in self.versions:
            self.manifests.setdefault(version, demo_manifest(version))

    def factory(self, settings=None) -> httpx.AsyncClient:
        token = GITLAB_TOKEN
        if settings is not None and settings.modules_gitlab_token is not None:
            token = settings.modules_gitlab_token.get_secret_value()
        return httpx.AsyncClient(
            transport=httpx.MockTransport(self.handle),
            base_url="https://gitlab.test",
            headers={"PRIVATE-TOKEN": token},
        )

    def _version_for_tag(self, tag: str | None) -> str | None:
        return next((version for version, item in self.versions.items() if item == tag), None)

    def archive_for(self, version: str) -> bytes:
        """Архив версии: общий подменённый или собранный из демо-пакета."""
        if self.archive is not None:
            return self.archive
        if version not in self.archives:
            self.archives[version] = build_archive(version)
        return self.archives[version]

    def archive_checksums(self, key: str = DEMO_KEY) -> dict[str, str]:
        """Ожидаемые SHA-256 архивов: `key@version` → hex."""
        return {
            f"{key}@{version}": archive_sha256(self.archive_for(version))
            for version in self.versions
        }

    async def handle(self, request: httpx.Request) -> httpx.Response:
        self.calls.append(request.url.path)
        if self.network_error:
            raise httpx.ConnectError("gitlab недоступен", request=request)
        if self.status != 200:
            return httpx.Response(self.status, json={"message": "error"})
        if request.headers.get("PRIVATE-TOKEN") != self.token:
            return httpx.Response(401, json={"message": "401 Unauthorized"})
        path = request.url.path
        tags_path = f"/api/v4/projects/{self.project_id}/repository/tags"
        manifest_path = f"/api/v4/projects/{self.project_id}/repository/files/manifest.json/raw"
        archive_path = f"/api/v4/projects/{self.project_id}/repository/archive.tar.gz"
        if path == f"/api/v4/groups/{self.group}/projects":
            return httpx.Response(200, json=[{"id": self.project_id, "path": "demo"}])
        if path == tags_path:
            return httpx.Response(200, json=[{"name": tag} for tag in self.versions.values()])
        if path == manifest_path:
            version = self._version_for_tag(request.url.params.get("ref"))
            if version is None:
                return httpx.Response(404, json={"message": "404 File Not Found"})
            return httpx.Response(200, json=self.manifests[version])
        if path == archive_path:
            version = self._version_for_tag(request.url.params.get("sha"))
            if version is None:
                return httpx.Response(404, json={"message": "404 Not Found"})
            payload = self.archive_for(version)
            return httpx.Response(200, content=payload)
        return httpx.Response(404, json={"message": "404 Project Not Found"})


def patch_gitlab(monkeypatch, fake: FakeGitLab) -> Callable[[], None]:
    """Подменяет HTTP-клиент GitLab моком: каждый вызов — новый клиент."""
    from app.core.modules import sources

    monkeypatch.setattr(sources, "build_gitlab_client", fake.factory)
    return fake.factory
