"""Миграции: таблицы ядра 0009 и изолированные миграции модуля."""

import sqlite3
from pathlib import Path

from alembic import command
from alembic.config import Config

from app.core.modules import migrate
from tests.modules_support import DEMO_DIR, DEMO_KEY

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
