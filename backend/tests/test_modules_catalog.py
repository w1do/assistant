"""Каталог модулей: локальные пакеты и закрытый GitLab, ошибки доступа и сети."""

from tests.modules_support import (  # noqa: F401 - фикстуры импортируются в тест
    DEMO_KEY,
    FakeGitLab,
    archive_sha256,
    build_archive,
    configure_modules,
    modules_app_fixture,
    modules_client_fixture,
    modules_db_fixture,
    modules_env_fixture,
    owner_session,
    patch_gitlab,
    write_module_package,
)


async def test_local_catalog_lists_demo_module(modules_client) -> None:
    owner = await owner_session(modules_client)
    workspace_id = await _workspace_id(modules_client, owner)

    response = await modules_client.get(
        f"/api/v1/workspaces/{workspace_id}/modules", headers=_auth(owner)
    )

    assert response.status_code == 200, response.text
    [card] = response.json()
    assert card["key"] == DEMO_KEY
    assert card["name"] == "Демо-модуль"
    assert card["source"] == "local"
    assert card["available_version"] == "1.0.0"
    assert card["core_api"] == 1
    assert card["frontend"] == "demo"
    assert card["scenario_nodes"] == ["demo"]
    assert card["installed"] is None


async def test_gitlab_catalog_merges_group_projects(modules_client, monkeypatch, tmp_path) -> None:
    configure_modules(monkeypatch, tmp_path, local_dir=tmp_path / "empty-modules", gitlab=True)
    patch_gitlab(monkeypatch, FakeGitLab())
    owner = await owner_session(modules_client)
    workspace_id = await _workspace_id(modules_client, owner)

    response = await modules_client.get(
        f"/api/v1/workspaces/{workspace_id}/modules", headers=_auth(owner)
    )

    assert response.status_code == 200, response.text
    [card] = response.json()
    assert card["key"] == DEMO_KEY
    assert card["source"] == "gitlab"
    assert card["available_version"] == "1.1.0"


async def test_gitlab_invalid_token_denies_access(modules_client, monkeypatch, tmp_path) -> None:
    configure_modules(
        monkeypatch,
        tmp_path,
        local_dir=tmp_path / "empty-modules",
        gitlab=True,
        gitlab_token="bad-token",
    )
    patch_gitlab(monkeypatch, FakeGitLab())
    owner = await owner_session(modules_client)
    workspace_id = await _workspace_id(modules_client, owner)

    response = await modules_client.get(
        f"/api/v1/workspaces/{workspace_id}/modules", headers=_auth(owner)
    )

    assert response.status_code == 403, response.text
    assert response.json()["error"]["code"] == "module_access_denied"


async def test_gitlab_network_error_is_502(modules_client, monkeypatch, tmp_path) -> None:
    configure_modules(monkeypatch, tmp_path, local_dir=tmp_path / "empty-modules", gitlab=True)
    fake = FakeGitLab()
    fake.network_error = True
    patch_gitlab(monkeypatch, fake)
    owner = await owner_session(modules_client)
    workspace_id = await _workspace_id(modules_client, owner)

    response = await modules_client.get(
        f"/api/v1/workspaces/{workspace_id}/modules", headers=_auth(owner)
    )

    assert response.status_code == 502, response.text
    assert response.json()["error"]["code"] == "module_source_unavailable"


async def test_archive_with_traversal_is_rejected(modules_client, monkeypatch, tmp_path) -> None:
    """Архив модуля с «../» не распаковывается: установка падает с 422."""
    payload = build_archive("1.0.0", extra_paths=["../evil.txt"])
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
    workspace_id = await _workspace_id(modules_client, owner)

    response = await modules_client.post(
        f"/api/v1/workspaces/{workspace_id}/modules/{DEMO_KEY}/install",
        json={"version": "1.0.0"},
        headers=_auth(owner),
    )

    assert response.status_code == 422, response.text
    assert response.json()["error"]["code"] == "module_incompatible"
    cache = tmp_path / "modules-cache"
    assert not (cache.parent / "evil.txt").exists()
    assert not (cache / DEMO_KEY / "1.0.0").exists()


async def test_incompatible_core_api_is_rejected(modules_client, monkeypatch, tmp_path) -> None:
    modules_dir = tmp_path / "broken-modules"
    write_module_package(modules_dir, key="broken", core_api=99)
    configure_modules(monkeypatch, tmp_path, local_dir=modules_dir)
    owner = await owner_session(modules_client)
    workspace_id = await _workspace_id(modules_client, owner)

    response = await modules_client.post(
        f"/api/v1/workspaces/{workspace_id}/modules/broken/install",
        json={},
        headers=_auth(owner),
    )

    assert response.status_code == 422, response.text
    assert response.json()["error"]["code"] == "module_incompatible"


async def test_install_unknown_module_is_404(modules_client) -> None:
    owner = await owner_session(modules_client)
    workspace_id = await _workspace_id(modules_client, owner)

    response = await modules_client.post(
        f"/api/v1/workspaces/{workspace_id}/modules/ghost/install",
        json={},
        headers=_auth(owner),
    )

    assert response.status_code == 404, response.text
    assert response.json()["error"]["code"] == "module_not_found"


async def test_catalog_list_pagination(modules_client) -> None:
    owner = await owner_session(modules_client)
    workspace_id = await _workspace_id(modules_client, owner)
    base = f"/api/v1/workspaces/{workspace_id}/modules"

    first = await modules_client.get(base, params={"page": 1, "page_size": 1}, headers=_auth(owner))
    assert first.status_code == 200, first.text
    assert [card["key"] for card in first.json()] == [DEMO_KEY]

    second = await modules_client.get(
        base, params={"page": 2, "page_size": 1}, headers=_auth(owner)
    )
    assert second.json() == []

    too_big = await modules_client.get(base, params={"page_size": 201}, headers=_auth(owner))
    assert too_big.status_code == 422


def _auth(session: dict) -> dict[str, str]:
    return {"Authorization": f"Bearer {session['token']}"}


async def _workspace_id(client, owner: dict) -> str:
    response = await client.post(
        "/api/v1/workspaces", json={"name": "Проект"}, headers=_auth(owner)
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]
