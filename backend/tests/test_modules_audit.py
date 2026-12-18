"""Журнал действий модульной системы: установка, удаление и тумблеры ассистента."""

import json

from httpx import AsyncClient

from tests.conftest import auth_headers
from tests.modules_support import (  # noqa: F401 - фикстуры импортируются в тест
    DEMO_KEY,
    FakeGitLab,
    configure_modules,
    make_assistant,
    make_workspace,
    modules_app_fixture,
    modules_client_fixture,
    modules_db_fixture,
    modules_env_fixture,
    owner_session,
    patch_gitlab,
)


async def _workspace_audit(client: AsyncClient, user: dict, workspace_id: str) -> list[dict]:
    response = await client.get(
        f"/api/v1/workspaces/{workspace_id}/audit-logs",
        headers=auth_headers(user["token"]),
    )
    assert response.status_code == 200, response.text
    return response.json()


async def test_module_lifecycle_is_audited(modules_client, monkeypatch, tmp_path) -> None:
    configure_modules(monkeypatch, tmp_path, local_dir=tmp_path / "empty-modules", gitlab=True)
    patch_gitlab(monkeypatch, FakeGitLab())
    owner = await owner_session(modules_client)
    workspace_id = (await make_workspace(modules_client, owner["token"], "Журнал модулей"))["id"]
    headers = auth_headers(owner["token"])
    install_url = f"/api/v1/workspaces/{workspace_id}/modules/{DEMO_KEY}/install"

    first = await modules_client.post(install_url, json={"version": "1.0.0"}, headers=headers)
    assert first.status_code == 200, first.text
    rows = await _workspace_audit(modules_client, owner, workspace_id)
    installed = [row for row in rows if row["action"] == "module.installed"]
    assert len(installed) == 1
    assert installed[0]["workspace_id"] == workspace_id
    assert installed[0]["actor_email"] == owner["email"]
    assert installed[0]["target_type"] == "module"
    assert installed[0]["target_id"] == DEMO_KEY
    assert installed[0]["details"] == {
        "module_key": DEMO_KEY,
        "version": "1.0.0",
        "previous_version": None,
    }

    same = await modules_client.post(install_url, json={"version": "1.0.0"}, headers=headers)
    assert same.status_code == 200, same.text
    rows = await _workspace_audit(modules_client, owner, workspace_id)
    assert len([row for row in rows if row["action"] == "module.installed"]) == 1

    updated = await modules_client.post(install_url, json={"version": "1.1.0"}, headers=headers)
    assert updated.status_code == 200, updated.text
    rows = await _workspace_audit(modules_client, owner, workspace_id)
    installed = [row for row in rows if row["action"] == "module.installed"]
    assert len(installed) == 2
    assert installed[0]["details"] == {
        "module_key": DEMO_KEY,
        "version": "1.1.0",
        "previous_version": "1.0.0",
    }

    assistant = await make_assistant(modules_client, owner["token"], workspace_id)
    toggle_url = (
        f"/api/v1/workspaces/{workspace_id}/assistants/{assistant['id']}/modules/{DEMO_KEY}"
    )
    enabled = await modules_client.put(
        toggle_url,
        json={"enabled": True, "settings": {"secret_token": "top-secret"}},
        headers=headers,
    )
    assert enabled.status_code == 200, enabled.text
    rows = await _workspace_audit(modules_client, owner, workspace_id)
    toggles = [row for row in rows if row["action"] == "module.assistant_settings_updated"]
    assert len(toggles) == 1
    assert toggles[0]["workspace_id"] == workspace_id
    assert toggles[0]["actor_email"] == owner["email"]
    assert toggles[0]["target_type"] == "assistant_module"
    assert toggles[0]["target_id"] == DEMO_KEY
    assert toggles[0]["details"] == {
        "assistant_id": assistant["id"],
        "enabled": True,
        "module_key": DEMO_KEY,
    }
    assert "top-secret" not in json.dumps(toggles[0])

    removed = await modules_client.delete(
        f"/api/v1/workspaces/{workspace_id}/modules/{DEMO_KEY}", headers=headers
    )
    assert removed.status_code == 200, removed.text
    rows = await _workspace_audit(modules_client, owner, workspace_id)
    uninstalled = [row for row in rows if row["action"] == "module.uninstalled"]
    assert len(uninstalled) == 1
    assert uninstalled[0]["workspace_id"] == workspace_id
    assert uninstalled[0]["target_type"] == "module"
    assert uninstalled[0]["target_id"] == DEMO_KEY
    assert uninstalled[0]["details"] == {"module_key": DEMO_KEY, "version": "1.1.0"}

    denied = await modules_client.put(toggle_url, json={"enabled": False}, headers=headers)
    assert denied.status_code == 409
    rows = await _workspace_audit(modules_client, owner, workspace_id)
    assert len([row for row in rows if row["action"] == "module.assistant_settings_updated"]) == 1


async def test_failed_module_install_does_not_audit(modules_client, monkeypatch, tmp_path) -> None:
    package = tmp_path / "broken-modules" / "broken"
    package.mkdir(parents=True)
    (package / "manifest.json").write_text(
        json.dumps(
            {
                "key": "broken",
                "name": "Сломанный",
                "description": "",
                "version": "1.0.0",
                "core_api": 1,
                "backend": "module.py",
                "scenario_nodes": [],
            }
        ),
        encoding="utf-8",
    )
    (package / "module.py").write_text("value = 1\n", encoding="utf-8")
    configure_modules(monkeypatch, tmp_path, local_dir=tmp_path / "broken-modules")
    owner = await owner_session(modules_client)
    workspace_id = (await make_workspace(modules_client, owner["token"], "Сбой модуля"))["id"]

    response = await modules_client.post(
        f"/api/v1/workspaces/{workspace_id}/modules/broken/install",
        json={},
        headers=auth_headers(owner["token"]),
    )
    assert response.status_code == 422, response.text
    assert response.json()["error"]["code"] == "module_incompatible"
    assert await _workspace_audit(modules_client, owner, workspace_id) == []
