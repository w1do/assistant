"""Миграция 0011: политика страховки у существующих ассистентов и журнал событий."""

import sqlite3
from pathlib import Path
from uuid import uuid4

from alembic import command
from alembic.config import Config

BACKEND_ROOT = Path(__file__).resolve().parents[1]
PREVIOUS_REVISION = "0010_leads"
GUARD_REVISION = "0011_assistant_guard_policy"


def alembic_config(database_url: str) -> Config:
    config = Config(str(BACKEND_ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_ROOT / "alembic"))
    return config


def connect(db_path: Path) -> sqlite3.Connection:
    return sqlite3.connect(db_path)


def columns(db_path: Path, table: str) -> set[str]:
    connection = connect(db_path)
    try:
        return {row[1] for row in connection.execute(f"PRAGMA table_info({table})")}
    finally:
        connection.close()


def tables(db_path: Path) -> set[str]:
    connection = connect(db_path)
    try:
        rows = connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
        return {row[0] for row in rows}
    finally:
        connection.close()


def indexes(db_path: Path) -> set[str]:
    connection = connect(db_path)
    try:
        rows = connection.execute("SELECT name FROM sqlite_master WHERE type = 'index'").fetchall()
        return {row[0] for row in rows}
    finally:
        connection.close()


def insert_assistant(db_path: Path) -> str:
    """Ассистент без полей политики — схема до 0011."""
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
    connection.commit()
    connection.close()
    return assistant_id


def test_migration_adds_policy_and_guard_events(tmp_path, monkeypatch) -> None:
    db_path = tmp_path / "guard.db"
    database_url = f"sqlite+aiosqlite:///{db_path}"
    monkeypatch.setenv("ALEMBIC_DATABASE_URL", database_url)
    config = alembic_config(database_url)

    command.upgrade(config, PREVIOUS_REVISION)
    assistant_id = insert_assistant(db_path)
    command.upgrade(config, GUARD_REVISION)

    assert {"strict_mode", "topic_scope", "blocked_topics"} <= columns(db_path, "assistants")
    assert "guard_events" in tables(db_path)
    assert {
        "id",
        "assistant_id",
        "kind",
        "reason",
        "snippet",
        "created_at",
    } <= columns(db_path, "guard_events")
    assert "ix_guard_events_assistant_id" in indexes(db_path)

    connection = connect(db_path)
    try:
        row = connection.execute(
            "SELECT strict_mode, topic_scope, blocked_topics FROM assistants WHERE id = ?",
            (assistant_id,),
        ).fetchone()
    finally:
        connection.close()
    # Существующий ассистент получает строгий режим и пустой набор тем.
    # SQLite хранит boolean как текст, поэтому принимаем и «true», и 1.
    assert row[0] in (1, "true", True)
    assert row[1] is None
    assert row[2] in ("[]", "", None)

    command.downgrade(config, PREVIOUS_REVISION)

    assert not {"strict_mode", "topic_scope", "blocked_topics"} & columns(db_path, "assistants")
    assert "guard_events" not in tables(db_path)
