"""Миграции: таблицы ядра 0009 и изолированные миграции модуля."""

import asyncio
import sqlite3
import time
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import select

from app.core.config import get_settings
from app.core.errors import ModuleMigrationError
from app.core.modules import migrate, service
from app.core.modules.models import InstalledModule
from app.modules.workspaces.models import Workspace
from app.shared.enums import ModuleStatus
from tests.modules_support import (  # noqa: F401 - фикстуры импортируются в тест
    DEMO_DIR,
    DEMO_KEY,
    make_account_rows,
    modules_db_fixture,
    modules_env_fixture,
)

BACKEND_ROOT = Path(__file__).resolve().parents[1]
PREVIOUS_REVISION = "0008_billing_hardening"
MODULES_REVISION = "0009_modules"


def alembic_config(database_url: str) -> Config:
    config = Config(str(BACKEND_ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_ROOT / "alembic"))
    return config


def tables(db_path: Path) -> set[str]:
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


def columns(db_path: Path, table: str) -> set[str]:
    connection = sqlite3.connect(db_path)
    try:
        return {row[1] for row in connection.execute(f"PRAGMA table_info({table})")}
    finally:
        connection.close()


def test_migration_0009_applies_and_rolls_back(tmp_path, monkeypatch) -> None:
    db_path = tmp_path / "modules-core.db"
    database_url = f"sqlite+aiosqlite:///{db_path}"
    monkeypatch.setenv("ALEMBIC_DATABASE_URL", database_url)
    config = alembic_config(database_url)

    command.upgrade(config, MODULES_REVISION)

    assert {"installed_modules", "assistant_modules"} <= tables(db_path)
    assert {
        "workspace_id",
        "module_key",
        "version",
        "source",
        "status",
        "error",
        "installed_at",
        "updated_at",
    } <= columns(db_path, "installed_modules")
    assert {
        "assistant_id",
        "module_key",
        "enabled",
        "settings",
        "updated_at",
    } <= columns(db_path, "assistant_modules")

    command.downgrade(config, PREVIOUS_REVISION)
    assert not {"installed_modules", "assistant_modules"} & tables(db_path)

    command.upgrade(config, MODULES_REVISION)
    assert {"installed_modules", "assistant_modules"} <= tables(db_path)


def test_module_migrations_use_own_version_table(tmp_path) -> None:
    db_path = tmp_path / "demo-module.db"
    database_url = f"sqlite+aiosqlite:///{db_path}"
    migrations_dir = DEMO_DIR / "migrations"

    migrate.apply_module_migrations(DEMO_KEY, migrations_dir, database_url)
    migrate.apply_module_migrations(DEMO_KEY, migrations_dir, database_url)

    assert {"demo_items", "alembic_version_demo"} <= tables(db_path)
    # Таблица версий ядра миграциями модуля не создаётся и не трогается.
    assert "alembic_version" not in tables(db_path)
    connection = sqlite3.connect(db_path)
    try:
        versions = connection.execute("SELECT version_num FROM alembic_version_demo").fetchall()
    finally:
        connection.close()
    assert versions == [("0001_demo_items",)]


def test_apply_known_modules_passes_local_packages(tmp_path) -> None:
    db_path = tmp_path / "known-modules.db"
    database_url = f"sqlite+aiosqlite:///{db_path}"

    applied = migrate.apply_known_modules({DEMO_KEY: DEMO_DIR}, database_url)

    assert applied == [(DEMO_KEY, "1.0.0")]
    assert "demo_items" in tables(db_path)


async def test_parallel_module_migrations_run_upgrade_sequentially(tmp_path, monkeypatch) -> None:
    db_path = tmp_path / "parallel-module.db"
    database_url = f"sqlite+aiosqlite:///{db_path}"
    active = 0
    max_active = 0
    calls: list[str] = []

    def slow_apply(module_key: str, migrations_dir: Path, url: str | None = None) -> None:
        nonlocal active, max_active
        active += 1
        max_active = max(max_active, active)
        calls.append(module_key)
        time.sleep(0.1)
        active -= 1

    monkeypatch.setattr(migrate, "apply_module_migrations", slow_apply)
    await asyncio.gather(
        *(
            migrate.apply_module_migrations_async(DEMO_KEY, DEMO_DIR / "migrations", database_url)
            for _ in range(3)
        )
    )
    assert calls == [DEMO_KEY] * 3
    assert max_active == 1


async def test_install_migration_failure_marks_failed_and_allows_retry(
    modules_db, monkeypatch
) -> None:
    attempts = 0
    real_apply = migrate.apply_module_migrations_async

    async def failing_apply(
        module_key: str, migrations_dir: Path, database_url: str | None = None
    ) -> None:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise RuntimeError("alembic: relation already exists")
        await real_apply(module_key, migrations_dir, database_url)

    monkeypatch.setattr(migrate, "apply_module_migrations_async", failing_apply)
    workspace_id, _ = await make_account_rows(modules_db)
    async with modules_db() as session:
        workspace = await session.get(Workspace, workspace_id)
        assert workspace is not None
        with pytest.raises(ModuleMigrationError) as exc_info:
            await service.install_module(session, workspace, DEMO_KEY, settings=get_settings())
        assert exc_info.value.code == "module_migration_failed"
        assert "Не удалось применить миграции модуля" in exc_info.value.message
        installed = await session.scalar(select(InstalledModule))
        assert installed is not None
        assert installed.status is ModuleStatus.FAILED
        assert installed.error is not None
        assert "Не удалось применить миграции модуля" in installed.error

        retried = await service.install_module(
            session, workspace, DEMO_KEY, settings=get_settings()
        )
        assert retried.status is ModuleStatus.INSTALLED
        assert retried.error is None
