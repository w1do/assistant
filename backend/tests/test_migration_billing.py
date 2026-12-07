"""Миграция 0008: биллинг-харденинг и обратимый откат; 0007 схлопывает дубли чата."""

import sqlite3
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config

BACKEND_ROOT = Path(__file__).resolve().parents[1]
PREVIOUS_REVISION = "0007_channels_billing_public_api"
LEGACY_REVISION = "0006_scenario_triggers"
HARDENING_REVISION = "0008_billing_hardening"
CHAT_ID = 777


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
        return {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            ).fetchall()
        }
    finally:
        connection.close()


def indexes(db_path: Path) -> set[str]:
    connection = connect(db_path)
    try:
        return {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'index'"
            ).fetchall()
        }
    finally:
        connection.close()


def insert_account(db_path: Path) -> tuple[str, str]:
    """Владелец, аккаунт, ассистент и сценарий — минимум для строк истории и ключей."""
    connection = connect(db_path)
    cursor = connection.cursor()
    user_id, workspace_id, assistant_id, scenario_id = (
        str(uuid4()),
        str(uuid4()),
        str(uuid4()),
        str(uuid4()),
    )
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
        "INSERT INTO scenario (id, workspace_id, name, status, current_version, priority,"
        " triggers, is_read_only, created_at, updated_at)"
        " VALUES (?, ?, 'Сценарий', 'published', 1, 0, '[]', 0, datetime('now'), datetime('now'))",
        (scenario_id, workspace_id),
    )
    connection.commit()
    connection.close()
    return workspace_id, assistant_id


def insert_dialog_state(
    db_path: Path,
    *,
    workspace_id: str,
    assistant_id: str,
    external_user_id: str,
    channel: str,
    updated_at: str,
) -> None:
    """Строка состояния диалога в схеме 0007: чат общий, каналы разные."""
    connection = connect(db_path)
    connection.execute(
        "INSERT INTO scenario_dialog_state (id, workspace_id, assistant_id, scenario_id,"
        " chat_id, channel, external_user_id, awaiting_input, collected_fields,"
        " created_at, updated_at)"
        " VALUES (?, ?, ?, NULL, ?, ?, ?, 0, '{}', datetime('now'), ?)",
        (str(uuid4()), workspace_id, assistant_id, CHAT_ID, channel, external_user_id, updated_at),
    )
    connection.commit()
    connection.close()


def insert_api_key(
    db_path: Path, *, assistant_id: str, key_hash: str, created_at: str, is_active: int = 1
) -> None:
    connection = connect(db_path)
    connection.execute(
        "INSERT INTO api_keys (id, assistant_id, key_hash, prefix, last4, is_active,"
        " created_at, updated_at)"
        " VALUES (?, ?, ?, 'ast_', 'cdef', ?, ?, ?)",
        (str(uuid4()), assistant_id, key_hash, is_active, created_at, created_at),
    )
    connection.commit()
    connection.close()


def insert_request_log(db_path: Path, *, workspace_id: str, assistant_id: str) -> str:
    request_log_id = str(uuid4())
    connection = connect(db_path)
    connection.execute(
        "INSERT INTO request_logs (id, workspace_id, assistant_id, channel, question, status,"
        " is_fallback, base_price_minor, price_minor, charged_minor, created_at, updated_at)"
        " VALUES (?, ?, ?, 'api', 'Сколько идёт доставка?', 'succeeded', 0, 10, 10, 10,"
        " datetime('now'), datetime('now'))",
        (request_log_id, workspace_id, assistant_id),
    )
    connection.commit()
    connection.close()
    return request_log_id


def insert_charge(
    db_path: Path, *, workspace_id: str, request_log_id: str, created_at: str
) -> None:
    connection = connect(db_path)
    connection.execute(
        "INSERT INTO balance_transactions (id, workspace_id, kind, amount_minor,"
        " balance_after_minor, request_log_id, created_at)"
        " VALUES (?, ?, 'charge', -10, -10, ?, ?)",
        (str(uuid4()), workspace_id, request_log_id, created_at),
    )
    connection.commit()
    connection.close()


def test_migration_0008_applies_and_rolls_back(tmp_path, monkeypatch) -> None:
    db_path = tmp_path / "hardening.db"
    database_url = f"sqlite+aiosqlite:///{db_path}"
    monkeypatch.setenv("ALEMBIC_DATABASE_URL", database_url)
    config = alembic_config(database_url)

    command.upgrade(config, PREVIOUS_REVISION)
    workspace_id, assistant_id = insert_account(db_path)
    insert_api_key(
        db_path,
        assistant_id=assistant_id,
        key_hash="a" * 64,
        created_at="2026-12-01 10:00:00",
    )
    insert_api_key(
        db_path,
        assistant_id=assistant_id,
        key_hash="b" * 64,
        created_at="2026-12-02 10:00:00",
    )

    command.upgrade(config, HARDENING_REVISION)

    assert {
        "expires_at",
        "max_redemptions",
        "redemptions_count",
    } <= columns(db_path, "promo_codes")
    assert "promo_redemptions" in tables(db_path)
    assert "idempotency_key" in columns(db_path, "balance_transactions")
    assert "api_enabled" in columns(db_path, "assistants")
    assert {
        "uq_api_keys_active_per_assistant",
        "uq_balance_transactions_idempotency_key",
        "uq_balance_transactions_charge_request_log",
    } <= indexes(db_path)

    connection = connect(db_path)
    try:
        keys = connection.execute(
            "SELECT key_hash, is_active FROM api_keys WHERE assistant_id = ? ORDER BY created_at",
            (assistant_id,),
        ).fetchall()
        [(api_enabled,)] = connection.execute(
            "SELECT api_enabled FROM assistants WHERE id = ?", (assistant_id,)
        ).fetchall()
        counts = connection.execute("SELECT redemptions_count FROM promo_codes").fetchall()
    finally:
        connection.close()
    # Второй активный ключ отозван: остаётся самый новый.
    assert keys == [("a" * 64, 0), ("b" * 64, 1)]
    # SQLite хранит server_default=true строкой, PostgreSQL — boolean.
    assert str(api_enabled).lower() in {"1", "true"}
    assert counts == []
    assert workspace_id

    command.downgrade(config, PREVIOUS_REVISION)

    assert not {"expires_at", "max_redemptions", "redemptions_count"} & columns(
        db_path, "promo_codes"
    )
    assert "promo_redemptions" not in tables(db_path)
    assert "idempotency_key" not in columns(db_path, "balance_transactions")
    assert "api_enabled" not in columns(db_path, "assistants")
    assert "uq_api_keys_active_per_assistant" not in indexes(db_path)

    # Повторное применение после отката проходит: миграция обратима.
    command.upgrade(config, HARDENING_REVISION)
    assert "api_enabled" in columns(db_path, "assistants")
    assert "promo_redemptions" in tables(db_path)


def test_migration_0008_stops_on_duplicate_charge_for_request_log(tmp_path, monkeypatch) -> None:
    """Два списания за одну задачу: миграция падает со списком request_log_id."""
    db_path = tmp_path / "duplicate-charges.db"
    database_url = f"sqlite+aiosqlite:///{db_path}"
    monkeypatch.setenv("ALEMBIC_DATABASE_URL", database_url)
    config = alembic_config(database_url)

    command.upgrade(config, PREVIOUS_REVISION)
    workspace_id, assistant_id = insert_account(db_path)
    request_log_id = insert_request_log(
        db_path, workspace_id=workspace_id, assistant_id=assistant_id
    )
    insert_charge(
        db_path,
        workspace_id=workspace_id,
        request_log_id=request_log_id,
        created_at="2026-12-01 10:00:00",
    )
    insert_charge(
        db_path,
        workspace_id=workspace_id,
        request_log_id=request_log_id,
        created_at="2026-12-01 10:05:00",
    )

    with pytest.raises(RuntimeError, match=request_log_id):
        command.upgrade(config, HARDENING_REVISION)

    # Миграция откатилась целиком: уникальный индекс не создан, колонки 0008 тоже нет.
    assert "uq_balance_transactions_charge_request_log" not in indexes(db_path)
    assert "idempotency_key" not in columns(db_path, "balance_transactions")


def test_migration_0007_downgrade_collapses_duplicate_chat_rows(tmp_path, monkeypatch) -> None:
    db_path = tmp_path / "rollback.db"
    database_url = f"sqlite+aiosqlite:///{db_path}"
    monkeypatch.setenv("ALEMBIC_DATABASE_URL", database_url)
    config = alembic_config(database_url)

    command.upgrade(config, PREVIOUS_REVISION)
    workspace_id, assistant_id = insert_account(db_path)
    insert_dialog_state(
        db_path,
        workspace_id=workspace_id,
        assistant_id=assistant_id,
        external_user_id=str(CHAT_ID),
        channel="telegram",
        updated_at="2026-12-01 10:00:00",
    )
    insert_dialog_state(
        db_path,
        workspace_id=workspace_id,
        assistant_id=assistant_id,
        external_user_id="avito-1",
        channel="avito",
        updated_at="2026-12-05 10:00:00",
    )
    command.upgrade(config, HARDENING_REVISION)

    command.downgrade(config, LEGACY_REVISION)

    connection = connect(db_path)
    try:
        rows = connection.execute(
            "SELECT assistant_id, chat_id FROM scenario_dialog_state"
        ).fetchall()
    finally:
        connection.close()
    # Осталась самая свежая строка: уникальность по чату восстановлена без потерь схемы.
    assert rows == [(assistant_id, CHAT_ID)]

    command.upgrade(config, HARDENING_REVISION)
    assert "channel" in columns(db_path, "scenario_dialog_state")
