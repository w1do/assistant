"""Миграция 0007: история Telegram переезжает в единую модель каналов без потерь."""

import sqlite3
from pathlib import Path
from uuid import uuid4

from alembic import command
from alembic.config import Config

BACKEND_ROOT = Path(__file__).resolve().parents[1]
LEGACY_REVISION = "0006_scenario_triggers"
TELEGRAM_USER_ID = 777


def alembic_config(database_url: str) -> Config:
    config = Config(str(BACKEND_ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_ROOT / "alembic"))
    return config


def connect(db_path: Path) -> sqlite3.Connection:
    return sqlite3.connect(db_path)


def insert_legacy_history(db_path: Path) -> None:
    """Схема до 0007: диалог привязан к пользователю бота, канала в таблицах нет."""
    connection = connect(db_path)
    cursor = connection.cursor()
    user_id, workspace_id, assistant_id = str(uuid4()), str(uuid4()), str(uuid4())
    bot_user_id, conversation_id = str(uuid4()), str(uuid4())
    cursor.execute(
        "INSERT INTO users (id, email, password_hash, full_name, is_superadmin,"
        " is_email_confirmed, is_active, created_at, updated_at)"
        " VALUES (?, ?, 'hash', 'Владелец', 1, 1, 1, datetime('now'), datetime('now'))",
        (user_id, "owner@example.com"),
    )
    cursor.execute(
        "INSERT INTO workspaces (id, name, slug, owner_id, created_at, updated_at)"
        " VALUES (?, 'Аккаунт', 'account', ?, datetime('now'), datetime('now'))",
        (workspace_id, user_id),
    )
    cursor.execute(
        "INSERT INTO assistants (id, workspace_id, name, admin_ids, system_prompt, tone,"
        " language, is_active, webhook_secret, webhook_status, reactivation_enabled,"
        " reactivation_days, created_at, updated_at)"
        " VALUES (?, ?, 'Ассистент', '[]', '', 'neutral', 'auto', 1, 'secret', 'none', 0,"
        " 14, datetime('now'), datetime('now'))",
        (assistant_id, workspace_id),
    )
    cursor.execute(
        "INSERT INTO bot_users (id, assistant_id, telegram_user_id, tags, tags_manual,"
        " is_blocked, first_seen_at, messages_count)"
        " VALUES (?, ?, ?, '[]', '[]', 0, datetime('now'), 1)",
        (bot_user_id, assistant_id, TELEGRAM_USER_ID),
    )
    cursor.execute(
        "INSERT INTO conversations (id, assistant_id, bot_user_id, created_at)"
        " VALUES (?, ?, ?, datetime('now'))",
        (conversation_id, assistant_id, bot_user_id),
    )
    cursor.execute(
        "INSERT INTO messages (id, conversation_id, role, content, sources, is_fallback,"
        " is_escalation, created_at)"
        " VALUES (?, ?, 'user', 'Сколько идёт доставка?', '[]', 0, 0, datetime('now'))",
        (str(uuid4()), conversation_id),
    )
    scenario_id = str(uuid4())
    cursor.execute(
        "INSERT INTO scenario (id, workspace_id, name, status, current_version, priority,"
        " triggers, is_read_only, created_at, updated_at)"
        " VALUES (?, ?, 'Сценарий', 'published', 1, 0, '[]', 0, datetime('now'), datetime('now'))",
        (scenario_id, workspace_id),
    )
    cursor.execute(
        "INSERT INTO scenario_dialog_state (id, workspace_id, assistant_id, scenario_id,"
        " chat_id, awaiting_input, collected_fields, created_at, updated_at)"
        " VALUES (?, ?, ?, ?, ?, 0, '{}', datetime('now'), datetime('now'))",
        (str(uuid4()), workspace_id, assistant_id, scenario_id, TELEGRAM_USER_ID),
    )
    cursor.execute(
        "INSERT INTO intent_log (id, workspace_id, assistant_id, scenario_id, chat_id,"
        " intent, confidence, created_at)"
        " VALUES (?, ?, ?, ?, ?, 'Привет', 1.0, datetime('now'))",
        (str(uuid4()), workspace_id, assistant_id, scenario_id, TELEGRAM_USER_ID),
    )
    connection.commit()
    connection.close()


def columns(db_path: Path, table: str) -> set[str]:
    connection = connect(db_path)
    try:
        return {row[1] for row in connection.execute(f"PRAGMA table_info({table})")}
    finally:
        connection.close()


def test_migration_marks_existing_telegram_history(tmp_path, monkeypatch) -> None:
    db_path = tmp_path / "history.db"
    database_url = f"sqlite+aiosqlite:///{db_path}"
    monkeypatch.setenv("ALEMBIC_DATABASE_URL", database_url)
    config = alembic_config(database_url)

    command.upgrade(config, LEGACY_REVISION)
    insert_legacy_history(db_path)
    command.upgrade(config, "head")

    connection = connect(db_path)
    try:
        conversations = connection.execute(
            "SELECT channel, external_user_id, bot_user_id FROM conversations"
        ).fetchall()
        messages = connection.execute(
            "SELECT channel, external_user_id, content FROM messages"
        ).fetchall()
        dialogs = connection.execute(
            "SELECT channel, external_user_id, chat_id FROM scenario_dialog_state"
        ).fetchall()
        intents = connection.execute(
            "SELECT channel, external_user_id, chat_id FROM intent_log"
        ).fetchall()
        balances = connection.execute("SELECT balance_minor FROM workspaces").fetchall()
        tables = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            ).fetchall()
        }
        indexes = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'index'"
            ).fetchall()
        }
    finally:
        connection.close()

    [(channel, external_user_id, bot_user_id)] = conversations
    assert channel == "telegram"
    assert external_user_id == str(TELEGRAM_USER_ID)
    assert bot_user_id is not None
    [(message_channel, message_user, content)] = messages
    assert (message_channel, message_user, content) == (
        "telegram",
        str(TELEGRAM_USER_ID),
        "Сколько идёт доставка?",
    )
    assert dialogs == [("telegram", str(TELEGRAM_USER_ID), TELEGRAM_USER_ID)]
    assert intents == [("telegram", str(TELEGRAM_USER_ID), TELEGRAM_USER_ID)]
    assert balances == [(0,)]
    assert {
        "api_keys",
        "request_logs",
        "balance_transactions",
        "promo_codes",
        "billing_settings",
    } <= tables
    assert "ix_intent_log_assistant_created" in indexes
    assert "ix_scenario_generation_workspace_created" in indexes


def test_migration_downgrade_restores_telegram_only_schema(tmp_path, monkeypatch) -> None:
    db_path = tmp_path / "rollback.db"
    database_url = f"sqlite+aiosqlite:///{db_path}"
    monkeypatch.setenv("ALEMBIC_DATABASE_URL", database_url)
    config = alembic_config(database_url)

    command.upgrade(config, LEGACY_REVISION)
    insert_legacy_history(db_path)
    command.upgrade(config, "head")
    command.downgrade(config, LEGACY_REVISION)

    assert "channel" not in columns(db_path, "conversations")
    assert "external_user_id" not in columns(db_path, "messages")
    assert "balance_minor" not in columns(db_path, "workspaces")
    connection = connect(db_path)
    try:
        tables = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            ).fetchall()
        }
    finally:
        connection.close()
    assert "api_keys" not in tables
    assert "request_logs" not in tables
