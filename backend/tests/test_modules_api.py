"""Установка модулей: локальный источник, GitLab, обновление и тумблеры ассистента."""

import sqlite3
import sys
from pathlib import Path

from app.shared.enums import Role
from tests.conftest import register_and_login
from tests.modules_support import (  # noqa: F401 - фикстуры импортируются в тест
    DEMO_KEY,
    FakeGitLab,
    add_membership,
    assistant_module_row,
    configure_modules,
    install_module_row,
    make_assistant,
    modules_app_fixture,
    modules_client_fixture,
    modules_db_fixture,
    modules_env_fixture,
    owner_session,
    patch_gitlab,
)


def _auth(session: dict) -> dict[str, str]:
    return {"Authorization": f"Bearer {session['token']}"}


async def _workspace(client, owner: dict, name: str = "Проект модулей") -> str:
    response = await client.post("/api/v1/workspaces", json={"name": name}, headers=_auth(owner))
    assert response.status_code == 201, response.text
    return response.json()["id"]


def _tables(db_path: Path) -> set[str]:
    connection = sqlite3.connect(db_path)
    try:
        return {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            ).fetchall()
        }
    finally:
        connection.close()


async def _install(client, owner: dict, workspace_id: str, body: dict | None = None):
    return await client.post(
        f"/api/v1/workspaces/{workspace_id}/modules/{DEMO_KEY}/install",
        json=body or {},
        headers=_auth(owner),
    )


def _demo_module():
    return sys.modules["ext_modules.demo"]


async def test_install_from_local_applies_migrations(modules_client, tmp_path) -> None:
    owner = await owner_session(modules_client)
    workspace_id = await _workspace(modules_client, owner)

    response = await _install(modules_client, owner, workspace_id)

    assert response.status_code == 200, response.text
    card = response.json()
    assert card["key"] == DEMO_KEY
    assert card["source"] == "local"
    assert card["installed"]["version"] == "1.0.0"
    assert card["installed"]["status"] == "installed"
    assert card["installed"]["error"] is None
    # Хук установки модуля вызван после миграций.
    assert _demo_module().INSTALLED_VERSIONS == ["1.0.0"]
    # Миграции модуля применены в изолированной таблице версий.
    assert {"demo_items", "alembic_version_demo"} <= _tables(tmp_path / "modules.sqlite3")


async def test_install_same_version_is_idempotent(modules_client) -> None:
    owner = await owner_session(modules_client)
    workspace_id = await _workspace(modules_client, owner)

    first = await _install(modules_client, owner, workspace_id)
    second = await _install(modules_client, owner, workspace_id)

    assert first.status_code == second.status_code == 200
    assert first.json()["installed"] == second.json()["installed"]


async def test_install_from_gitlab_updates_version(modules_client, monkeypatch, tmp_path) -> None:
    configure_modules(monkeypatch, tmp_path, local_dir=tmp_path / "empty-modules", gitlab=True)
    patch_gitlab(monkeypatch, FakeGitLab())
    owner = await owner_session(modules_client)
    workspace_id = await _workspace(modules_client, owner)

    first = await _install(modules_client, owner, workspace_id, {"version": "1.0.0"})
    assert first.status_code == 200, first.text
    assert first.json()["source"] == "gitlab"
    assert first.json()["installed"]["version"] == "1.0.0"

    second = await _install(modules_client, owner, workspace_id, {"version": "1.1.0"})
    assert second.status_code == 200, second.text
    assert second.json()["installed"]["version"] == "1.1.0"
    assert second.json()["installed"]["status"] == "installed"
    # Обе версии распакованы в кэш артефактов.
    cache = tmp_path / "modules-cache" / DEMO_KEY
    assert (cache / "1.0.0" / "manifest.json").is_file()
    assert (cache / "1.1.0" / "manifest.json").is_file()


async def test_uninstall_keeps_module_data(modules_client, tmp_path) -> None:
    owner = await owner_session(modules_client)
    workspace_id = await _workspace(modules_client, owner)
    await _install(modules_client, owner, workspace_id)

    response = await modules_client.delete(
        f"/api/v1/workspaces/{workspace_id}/modules/{DEMO_KEY}", headers=_auth(owner)
    )

    assert response.status_code == 200, response.text
    assert response.json()["installed"]["status"] == "uninstalled"
    # Данные модуля (его таблицы) не удаляются при снятии статуса.
    assert "demo_items" in _tables(tmp_path / "modules.sqlite3")


async def test_assistant_toggle_keeps_settings(modules_client, modules_db) -> None:
    owner = await owner_session(modules_client)
    workspace_id = await _workspace(modules_client, owner)
    await _install(modules_client, owner, workspace_id)
    assistant = await make_assistant(modules_client, owner["token"], workspace_id)
    path = f"/api/v1/workspaces/{workspace_id}/assistants/{assistant['id']}/modules"

    initial = await modules_client.get(path, headers=_auth(owner))
    assert initial.status_code == 200, initial.text
    assert initial.json() == [
        {
            "key": DEMO_KEY,
            "name": "Демо-модуль",
            "enabled": False,
            "settings": {},
            "frontend": "demo",
            "scenario_nodes": ["demo"],
        }
    ]

    enabled = await modules_client.put(
        f"{path}/{DEMO_KEY}",
        json={"enabled": True, "settings": {"duration_minutes": 60}},
        headers=_auth(owner),
    )
    assert enabled.status_code == 200, enabled.text
    assert enabled.json()["enabled"] is True
    assert enabled.json()["settings"] == {"duration_minutes": 60}

    disabled = await modules_client.put(
        f"{path}/{DEMO_KEY}", json={"enabled": False}, headers=_auth(owner)
    )
    assert disabled.status_code == 200, disabled.text
    assert disabled.json()["enabled"] is False
    # Выключение не стирает настройки модуля у ассистента.
    assert disabled.json()["settings"] == {"duration_minutes": 60}


async def test_assistant_modules_pagination(modules_client) -> None:
    owner = await owner_session(modules_client)
    workspace_id = await _workspace(modules_client, owner)
    await _install(modules_client, owner, workspace_id)
    assistant = await make_assistant(modules_client, owner["token"], workspace_id)
    base = f"/api/v1/workspaces/{workspace_id}/assistants/{assistant['id']}/modules"

    first = await modules_client.get(base, params={"page": 1, "page_size": 1}, headers=_auth(owner))
    assert first.status_code == 200, first.text
    assert [item["key"] for item in first.json()] == [DEMO_KEY]

    second = await modules_client.get(
        base, params={"page": 2, "page_size": 1}, headers=_auth(owner)
    )
    assert second.json() == []

    too_big = await modules_client.get(base, params={"page_size": 201}, headers=_auth(owner))
    assert too_big.status_code == 422


async def test_toggle_requires_installed_module(modules_client) -> None:
    owner = await owner_session(modules_client)
    workspace_id = await _workspace(modules_client, owner)
    assistant = await make_assistant(modules_client, owner["token"], workspace_id)

    response = await modules_client.put(
        f"/api/v1/workspaces/{workspace_id}/assistants/{assistant['id']}/modules/{DEMO_KEY}",
        json={"enabled": True},
        headers=_auth(owner),
    )

    assert response.status_code == 409, response.text
    assert response.json()["error"]["code"] == "module_not_installed"


async def test_module_routes_guarded_by_toggle(
    modules_client, modules_db, monkeypatch, tmp_path
) -> None:
    configure_modules(monkeypatch, tmp_path, local_dir=tmp_path / "empty-modules")
    owner = await owner_session(modules_client)
    workspace_id = await _workspace(modules_client, owner)
    assistant = await make_assistant(modules_client, owner["token"], workspace_id)
    await install_module_row(modules_db, workspace_id)
    path = (
        f"/api/v1/workspaces/{workspace_id}/assistants/{assistant['id']}/modules/{DEMO_KEY}/items"
    )

    hidden = await modules_client.get(path, headers=_auth(owner))
    assert hidden.status_code == 404, hidden.text
    assert hidden.json()["error"]["code"] == "module_disabled"

    await assistant_module_row(modules_db, assistant["id"], enabled=True)
    visible = await modules_client.get(path, headers=_auth(owner))
    assert visible.status_code == 200, visible.text
    assert visible.json() == []


async def test_editor_reads_catalog_but_cannot_manage(modules_client, modules_db) -> None:
    owner = await owner_session(modules_client)
    workspace_id = await _workspace(modules_client, owner)
    editor = await register_and_login(modules_client, email="editor@example.com")
    await add_membership(modules_db, workspace_id, editor["id"], Role.EDITOR)
    await install_module_row(modules_db, workspace_id)
    assistant = await make_assistant(modules_client, owner["token"], workspace_id)

    catalog = await modules_client.get(
        f"/api/v1/workspaces/{workspace_id}/modules", headers=_auth(editor)
    )
    assert catalog.status_code == 200, catalog.text

    install = await _install(modules_client, editor, workspace_id)
    assert install.status_code == 403, install.text

    toggle = await modules_client.put(
        f"/api/v1/workspaces/{workspace_id}/assistants/{assistant['id']}/modules/{DEMO_KEY}",
        json={"enabled": True},
        headers=_auth(editor),
    )
    assert toggle.status_code == 403, toggle.text
