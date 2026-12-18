"""Целостность архивов модулей: SHA-256 из GitLab, маркер кэша и манифест."""

import pytest
from pydantic import ValidationError

from app.core.config import Settings, get_settings
from app.core.errors import ModuleIntegrityError
from app.core.modules import service, sources
from app.modules.workspaces.models import Workspace
from tests.modules_support import (  # noqa: F401 - фикстуры импортируются в тест
    DEMO_DIR,
    DEMO_KEY,
    FakeGitLab,
    archive_sha256,
    build_archive,
    configure_modules,
    demo_manifest,
    make_account_rows,
    modules_app_fixture,
    modules_client_fixture,
    modules_db_fixture,
    modules_env_fixture,
    owner_session,
    patch_gitlab,
)


def _auth(session: dict) -> dict[str, str]:
    return {"Authorization": f"Bearer {session['token']}"}


async def _workspace(client, owner: dict) -> str:
    response = await client.post(
        "/api/v1/workspaces", json={"name": "Проект модулей"}, headers=_auth(owner)
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


async def _install(client, owner: dict, workspace_id: str, body: dict | None = None):
    return await client.post(
        f"/api/v1/workspaces/{workspace_id}/modules/{DEMO_KEY}/install",
        json=body or {},
        headers=_auth(owner),
    )


def _archive_calls(fake: FakeGitLab) -> int:
    return sum(path.endswith("/archive.tar.gz") for path in fake.calls)


async def test_install_from_gitlab_with_valid_checksum(
    modules_client, monkeypatch, tmp_path
) -> None:
    configure_modules(monkeypatch, tmp_path, local_dir=tmp_path / "empty-modules", gitlab=True)
    fake = FakeGitLab()
    patch_gitlab(monkeypatch, fake)
    owner = await owner_session(modules_client)
    workspace_id = await _workspace(modules_client, owner)

    response = await _install(modules_client, owner, workspace_id, {"version": "1.0.0"})

    assert response.status_code == 200, response.text
    assert response.json()["source"] == "gitlab"
    assert response.json()["installed"]["version"] == "1.0.0"
    root = tmp_path / "modules-cache" / DEMO_KEY / "1.0.0"
    assert (root / "manifest.json").is_file()
    marker = root / ".archive_sha256"
    assert marker.read_text(encoding="utf-8").strip() == fake.archive_checksums()["demo@1.0.0"]


async def test_install_without_checksum_is_integrity_failed(
    modules_client, monkeypatch, tmp_path
) -> None:
    configure_modules(
        monkeypatch,
        tmp_path,
        local_dir=tmp_path / "empty-modules",
        gitlab=True,
        archive_sha256="",
    )
    fake = FakeGitLab()
    patch_gitlab(monkeypatch, fake)
    owner = await owner_session(modules_client)
    workspace_id = await _workspace(modules_client, owner)

    response = await _install(modules_client, owner, workspace_id, {"version": "1.0.0"})

    assert response.status_code == 422, response.text
    error = response.json()["error"]
    assert error["code"] == "module_integrity_failed"
    assert error["details"] == {"key": DEMO_KEY, "version": "1.0.0"}
    assert "MODULES_ARCHIVE_SHA256" in error["message"]
    assert _archive_calls(fake) == 0
    assert not (tmp_path / "modules-cache" / DEMO_KEY / "1.0.0").exists()


async def test_install_with_wrong_checksum_is_integrity_failed(
    modules_client, monkeypatch, tmp_path
) -> None:
    configure_modules(
        monkeypatch,
        tmp_path,
        local_dir=tmp_path / "empty-modules",
        gitlab=True,
        archive_sha256=f"{DEMO_KEY}@1.0.0={'0' * 64}",
    )
    fake = FakeGitLab()
    patch_gitlab(monkeypatch, fake)
    owner = await owner_session(modules_client)
    workspace_id = await _workspace(modules_client, owner)

    response = await _install(modules_client, owner, workspace_id, {"version": "1.0.0"})

    assert response.status_code == 422, response.text
    error = response.json()["error"]
    assert error["code"] == "module_integrity_failed"
    assert error["details"]["key"] == DEMO_KEY
    assert error["details"]["version"] == "1.0.0"
    assert error["details"]["actual_sha256"] == archive_sha256(fake.archive_for("1.0.0"))
    cache = tmp_path / "modules-cache"
    assert not (cache / DEMO_KEY).exists()


@pytest.mark.parametrize("tamper", ["version", "key"])
async def test_archive_manifest_mismatch_is_integrity_failed(
    modules_client, monkeypatch, tmp_path, tamper: str
) -> None:
    if tamper == "version":
        payload = build_archive("1.0.0", manifest=demo_manifest("1.1.0"))
    else:
        payload = build_archive("1.0.0", manifest=demo_manifest(key="other"))
    configure_modules(
        monkeypatch,
        tmp_path,
        local_dir=tmp_path / "empty-modules",
        gitlab=True,
        archive_sha256=f"{DEMO_KEY}@1.0.0={archive_sha256(payload)}",
    )
    fake = FakeGitLab()
    fake.archive = payload
    patch_gitlab(monkeypatch, fake)
    owner = await owner_session(modules_client)
    workspace_id = await _workspace(modules_client, owner)

    response = await _install(modules_client, owner, workspace_id, {"version": "1.0.0"})

    assert response.status_code == 422, response.text
    assert response.json()["error"]["code"] == "module_integrity_failed"
    key_dir = tmp_path / "modules-cache" / DEMO_KEY
    assert not (key_dir / "1.0.0").exists()
    assert not (key_dir / ".1.0.0.tmp").exists()


async def test_cache_hit_with_matching_marker_skips_download(
    modules_env, monkeypatch, tmp_path
) -> None:
    configure_modules(monkeypatch, tmp_path, local_dir=tmp_path / "empty-modules", gitlab=True)
    fake = FakeGitLab()
    patch_gitlab(monkeypatch, fake)
    entry = await sources.resolve_entry(DEMO_KEY, version="1.0.0")

    root = await sources.download_artifact(entry)

    marker = root / ".archive_sha256"
    assert marker.read_text(encoding="utf-8").strip() == fake.archive_checksums()["demo@1.0.0"]
    assert _archive_calls(fake) == 1
    fake.calls.clear()

    repeated = await sources.download_artifact(entry)

    assert repeated == root
    assert _archive_calls(fake) == 0
    assert marker.is_file()


@pytest.mark.parametrize("marker", [None, "0" * 64])
async def test_cache_hit_without_valid_marker_redownloads(
    modules_env, monkeypatch, tmp_path, marker: str | None
) -> None:
    configure_modules(monkeypatch, tmp_path, local_dir=tmp_path / "empty-modules", gitlab=True)
    fake = FakeGitLab()
    patch_gitlab(monkeypatch, fake)
    entry = await sources.resolve_entry(DEMO_KEY, version="1.0.0")
    root = await sources.download_artifact(entry)
    (root / "module.py").write_text("tampered", encoding="utf-8")
    marker_path = root / ".archive_sha256"
    if marker is None:
        marker_path.unlink()
    else:
        marker_path.write_text(marker, encoding="utf-8")
    fake.calls.clear()

    rebuilt = await sources.download_artifact(entry)

    assert rebuilt == root
    assert _archive_calls(fake) == 1
    assert (
        marker_path.read_text(encoding="utf-8").strip() == (fake.archive_checksums()["demo@1.0.0"])
    )
    assert (root / "module.py").read_bytes() == (DEMO_DIR / "module.py").read_bytes()


async def test_cache_without_marker_redownloads_and_rejects_bad_checksum(
    modules_env, monkeypatch, tmp_path
) -> None:
    configure_modules(monkeypatch, tmp_path, local_dir=tmp_path / "empty-modules", gitlab=True)
    fake = FakeGitLab()
    patch_gitlab(monkeypatch, fake)
    entry = await sources.resolve_entry(DEMO_KEY, version="1.0.0")
    root = await sources.download_artifact(entry)
    (root / ".archive_sha256").unlink()
    fake.archive = build_archive("1.0.0", prefix="tampered-abc123")

    with pytest.raises(ModuleIntegrityError) as exc_info:
        await sources.download_artifact(entry)

    assert exc_info.value.status_code == 422
    assert exc_info.value.code == "module_integrity_failed"
    assert not root.exists()


async def test_local_module_install_does_not_require_checksum(modules_client) -> None:
    assert get_settings().modules_archive_sha256 == []
    owner = await owner_session(modules_client)
    workspace_id = await _workspace(modules_client, owner)

    response = await _install(modules_client, owner, workspace_id)

    assert response.status_code == 200, response.text
    assert response.json()["source"] == "local"
    assert response.json()["installed"]["version"] == "1.0.0"


async def test_install_module_propagates_integrity_error(modules_db, monkeypatch, tmp_path) -> None:
    configure_modules(
        monkeypatch,
        tmp_path,
        local_dir=tmp_path / "empty-modules",
        gitlab=True,
        archive_sha256="",
    )
    fake = FakeGitLab()
    patch_gitlab(monkeypatch, fake)
    workspace_id, _ = await make_account_rows(modules_db)

    async with modules_db() as session:
        workspace = await session.get(Workspace, workspace_id)
        assert workspace is not None
        with pytest.raises(ModuleIntegrityError) as exc_info:
            await service.install_module(
                session, workspace, DEMO_KEY, version="1.0.0", settings=get_settings()
            )

    assert exc_info.value.status_code == 422
    assert exc_info.value.code == "module_integrity_failed"
    assert _archive_calls(fake) == 0
    assert not (tmp_path / "modules-cache" / DEMO_KEY / "1.0.0").exists()


def test_settings_normalize_archive_sha256(monkeypatch) -> None:
    monkeypatch.setenv(
        "MODULES_ARCHIVE_SHA256",
        f" demo@1.0.0 = {'A' * 64} , booking@2.0.0={'b' * 64}, demo@1.0.0={'a' * 64} ",
    )

    settings = Settings(_env_file=None)

    assert settings.modules_archive_sha256 == [
        f"demo@1.0.0={'a' * 64}",
        f"booking@2.0.0={'b' * 64}",
    ]


@pytest.mark.parametrize(
    "value",
    [
        "demo@1.0.0",
        f"demo@1.0.0={'a' * 63}",
        f"demo@1.0.0={'g' * 64}",
        f"demo={'a' * 64}",
        f"Demo@1.0.0={'a' * 64}",
        f"demo@1.0={'a' * 64}",
        f"demo@1.0.0={'a' * 64}, demo@1.0.0={'b' * 64}",
    ],
)
def test_settings_reject_invalid_archive_sha256(monkeypatch, value: str) -> None:
    monkeypatch.setenv("MODULES_ARCHIVE_SHA256", value)

    with pytest.raises(ValidationError):
        Settings(_env_file=None)
