"""Миграция 0012: статусы заявок сводятся к `new` и `done`."""

import sqlite3
from pathlib import Path
from uuid import uuid4

from alembic import command
from alembic.config import Config

BACKEND_ROOT = Path(__file__).resolve().parents[1]
PREVIOUS_REVISION = "0011_assistant_guard_policy"
LEADS_REVISION = "0012_leads_without_confirmation"

# Заявки до 0012: решение администратора было трёхзначным.
LEGACY_STATUSES = ("new", "confirmed", "declined", "new")


def alembic_config(database_url: str) -> Config:
    config = Config(str(BACKEND_ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_ROOT / "alembic"))
    return config


def connect(db_path: Path) -> sqlite3.Connection:
    return sqlite3.connect(db_path)


def insert_leads(db_path: Path) -> list[str]:
    """Проект, ассистент и четыре заявки со старыми статусами."""
    connection = connect(db_path)
    cursor = connection.cursor()
    user_id, workspace_id, assistant_id = str(uuid4()), str(uuid4()), str(uuid4())
    cursor.execute(
        "INSERT INTO users (id, email, password_hash, full_name, is_superadmin,"
        " is_email_confirmed, is_active, created_at, updated_at)"
        " VALUES (?, ?, 'hash', 'Владелец', 1, 1, 1, datetime('now'), datetime('now'))",
        (user_id, "owner@example.com"),
    )
    cursor.execute(
        "INSERT INTO workspaces (id, name, slug, owner_id, created_at, updated_at)"
        " VALUES (?, 'Салон', 'salon', ?, datetime('now'), datetime('now'))",
        (workspace_id, user_id),
    )
    cursor.execute(
        "INSERT INTO assistants (id, workspace_id, name, admin_ids, system_prompt, tone,"
        " language, is_active, webhook_secret, webhook_status, reactivation_enabled,"
        " reactivation_days, created_at, updated_at)"
        " VALUES (?, ?, 'Ассистент', '[]', 'Промпт', 'neutral', 'auto', 1, 'secret', 'none',"
        " 0, 14, datetime('now'), datetime('now'))",
        (assistant_id, workspace_id),
    )
    lead_ids: list[str] = []
    for status in LEGACY_STATUSES:
        lead_id = str(uuid4())
        cursor.execute(
            "INSERT INTO leads (id, workspace_id, assistant_id, channel, external_user_id,"
            " source, details, status, delivery_status, delivered_count, delivery_errors,"
            " created_at, updated_at)"
            " VALUES (?, ?, ?, 'telegram', '777', 'chat', '{}', ?, 'pending', 0, '[]',"
            " datetime('now'), datetime('now'))",
            (lead_id, workspace_id, assistant_id, status),
        )
        lead_ids.append(lead_id)
    connection.commit()
    connection.close()
    return lead_ids


def statuses(db_path: Path, lead_ids: list[str]) -> list[str]:
    connection = connect(db_path)
    try:
        rows = connection.execute(
            "SELECT status FROM leads WHERE id IN (?, ?, ?, ?)",
            tuple(lead_ids),
        ).fetchall()
        return [row[0] for row in rows]
    finally:
        connection.close()


def test_migration_maps_decisions_to_done(tmp_path, monkeypatch) -> None:
    db_path = tmp_path / "leads.db"
    database_url = f"sqlite+aiosqlite:///{db_path}"
    monkeypatch.setenv("ALEMBIC_DATABASE_URL", database_url)
    config = alembic_config(database_url)

    command.upgrade(config, PREVIOUS_REVISION)
    lead_ids = insert_leads(db_path)
    command.upgrade(config, LEADS_REVISION)

    # Оба прежних решения означают одно: заявку уже посмотрели.
    assert sorted(statuses(db_path, lead_ids)) == ["done", "done", "new", "new"]


def test_migration_downgrade_restores_confirmed(tmp_path, monkeypatch) -> None:
    db_path = tmp_path / "leads_rollback.db"
    database_url = f"sqlite+aiosqlite:///{db_path}"
    monkeypatch.setenv("ALEMBIC_DATABASE_URL", database_url)
    config = alembic_config(database_url)

    command.upgrade(config, PREVIOUS_REVISION)
    lead_ids = insert_leads(db_path)
    command.upgrade(config, LEADS_REVISION)
    command.downgrade(config, PREVIOUS_REVISION)

    assert sorted(statuses(db_path, lead_ids)) == ["confirmed", "confirmed", "new", "new"]
