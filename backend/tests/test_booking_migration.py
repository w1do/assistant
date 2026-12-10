"""Миграция 0004 модуля «Записи»: предоплата и маппинг старых статусов."""

import sqlite3
from pathlib import Path
from uuid import uuid4

from alembic import command

from app.core.modules import migrate
from tests.booking_support import MODULES_DIR

BOOKING_KEY = "booking"
MIGRATIONS_DIR = MODULES_DIR / BOOKING_KEY / "migrations"
PREVIOUS_REVISION = "0003_booking_auto_release"
PREPAYMENT_REVISION = "0004_booking_prepayment"


def connect(db_path: Path) -> sqlite3.Connection:
    return sqlite3.connect(db_path)


def columns(db_path: Path, table: str) -> set[str]:
    connection = connect(db_path)
    try:
        return {row[1] for row in connection.execute(f"PRAGMA table_info({table})")}
    finally:
        connection.close()


def rows(db_path: Path, query: str) -> list[tuple]:
    connection = connect(db_path)
    try:
        return connection.execute(query).fetchall()
    finally:
        connection.close()


def execute(db_path: Path, *statements: str) -> None:
    connection = connect(db_path)
    try:
        for statement in statements:
            connection.execute(statement)
        connection.commit()
    finally:
        connection.close()


def config_for(database_url: str):
    return migrate.module_alembic_config(BOOKING_KEY, MIGRATIONS_DIR, database_url)


def create_core_stubs(db_path: Path) -> None:
    """Модуль живёт в схеме ядра: его внешние ключи смотрят на assistants и users."""
    execute(
        db_path,
        "CREATE TABLE assistants (id CHAR(32) PRIMARY KEY)",
        "CREATE TABLE users (id CHAR(32) PRIMARY KEY)",
    )


def seed_old_data(db_path: Path) -> dict[str, str]:
    """Данные схемы 0003: ожидание, принятая заявка, отказ, перенос и завершённая."""
    ids = {
        name: str(uuid4())
        for name in (
            "assistant",
            "settings",
            "free_slot",
            "pending_slot",
            "busy_slot",
            "done_slot",
            "target_slot",
            "resched_slot",
            "declined_slot",
            "appointment",
            "confirmed",
            "declined",
            "rescheduled",
            "completed",
            "created_event",
            "confirmed_event",
            "declined_event",
            "requested_event",
            "decl_reminder_event",
            "admin_reminder_event",
            "client_reminder_event",
        )
    }
    prefix = "2026-12-09"
    execute(
        db_path,
        f"INSERT INTO booking_settings (id, assistant_id, timezone, slot_duration_minutes,"
        f" work_days, work_start, work_end, breaks, horizon_days, pending_reminder_minutes,"
        f" client_reminder_enabled, client_reminder_hours, auto_release_enabled, updated_at)"
        f" VALUES ('{ids['settings']}', '{ids['assistant']}', 'Europe/Moscow', 60, '[]',"
        f" '09:00', '18:00', '[]', 14, 30, 1, 24, 1, '{prefix} 10:00:00')",
        *_slot_rows(ids, prefix),
        *_appointment_rows(ids, prefix),
        *_event_rows(ids, prefix),
    )
    return ids


def _slot_rows(ids: dict[str, str], prefix: str) -> list[str]:
    slots = {
        "free_slot": ("09:00", "free"),
        "pending_slot": ("10:00", "pending"),
        "busy_slot": ("11:00", "busy"),
        "done_slot": ("12:00", "busy"),
        "target_slot": ("13:00", "pending"),
        "resched_slot": ("14:00", "busy"),
        "declined_slot": ("15:00", "free"),
    }
    rows = []
    for name, (hour, status) in slots.items():
        starts = f"{prefix} {hour}:00"
        rows.append(
            "INSERT INTO booking_slots (id, assistant_id, starts_at, ends_at, status, source)"
            f" VALUES ('{ids[name]}', '{ids['assistant']}', '{starts}',"
            f" '{starts}', '{status}', 'grid')"
        )
    return rows


def _appointment_rows(ids: dict[str, str], prefix: str) -> list[str]:
    rows = [
        (ids["appointment"], ids["pending_slot"], "pending", None),
        (ids["confirmed"], ids["busy_slot"], "confirmed", None),
        (ids["declined"], ids["declined_slot"], "declined", None),
        (ids["rescheduled"], ids["resched_slot"], "reschedule_pending", ids["target_slot"]),
        (ids["completed"], ids["done_slot"], "completed", None),
    ]
    statements = []
    for appointment_id, slot_id, status, pending_slot in rows:
        pending_value = f"'{pending_slot}'" if pending_slot else "NULL"
        statements.append(
            "INSERT INTO booking_appointments (id, assistant_id, slot_id, pending_slot_id,"
            " status, client_channel, client_external_id, client_name, client_contact,"
            f" created_at, updated_at) VALUES ('{appointment_id}', '{ids['assistant']}',"
            f" '{slot_id}', {pending_value}, '{status}', 'telegram', '777001', 'Анна',"
            f" '@anna', '{prefix} 09:00:00', '{prefix} 09:00:00')"
        )
    return statements


def _event_rows(ids: dict[str, str], prefix: str) -> list[str]:
    events = [
        ("created_event", "appointment", "created"),
        ("confirmed_event", "confirmed", "confirmed"),
        ("declined_event", "declined", "declined"),
        ("requested_event", "rescheduled", "reschedule_requested"),
        ("decl_reminder_event", "rescheduled", "reschedule_declined"),
        ("admin_reminder_event", "appointment", "reminder_admin"),
        ("client_reminder_event", "confirmed", "reminder_client"),
    ]
    statements = []
    for name, appointment, kind in events:
        statements.append(
            "INSERT INTO booking_appointment_events (id, appointment_id, kind, actor, payload,"
            f" created_at) VALUES ('{ids[name]}', '{ids[appointment]}', '{kind}', 'client',"
            f" '{{}}', '{prefix} 09:30:00')"
        )
    return statements


def test_migration_maps_old_statuses_and_rolls_back(tmp_path) -> None:
    db_path = tmp_path / "booking-module.db"
    database_url = f"sqlite+aiosqlite:///{db_path}"
    config = config_for(database_url)
    create_core_stubs(db_path)
    command.upgrade(config, PREVIOUS_REVISION)
    ids = seed_old_data(db_path)

    command.upgrade(config, "head")

    assert {
        "prepayment_enabled",
        "prepayment_amount",
        "payment_details",
        "payment_recipient",
        "payment_hold_minutes",
        "receipt_max_attempts",
    } <= columns(db_path, "booking_settings")
    assert "pending_reminder_minutes" not in columns(db_path, "booking_settings")
    assert {
        "amount",
        "payment_deadline",
        "paid_at",
        "receipt_attempts",
        "receipt_file_unique_id",
        "receipt_check",
    } <= columns(db_path, "booking_appointments")
    assert "pending_slot_id" not in columns(db_path, "booking_appointments")
    assert "admin_reminded_at" not in columns(db_path, "booking_appointments")

    statuses = dict(rows(db_path, "SELECT id, status FROM booking_appointments"))
    assert statuses[ids["appointment"]] == "booked"
    assert statuses[ids["confirmed"]] == "booked"
    assert statuses[ids["declined"]] == "cancelled"
    assert statuses[ids["rescheduled"]] == "booked"
    # Значение completed модель знала и до миграции — оно остаётся как есть.
    assert statuses[ids["completed"]] == "completed"

    slot_statuses = dict(rows(db_path, "SELECT id, status FROM booking_slots"))
    assert slot_statuses[ids["pending_slot"]] == "busy"
    assert slot_statuses[ids["busy_slot"]] == "busy"
    assert slot_statuses[ids["free_slot"]] == "free"
    # Слот переноса, который держал запрос, снова свободен.
    assert slot_statuses[ids["target_slot"]] == "free"
    assert slot_statuses[ids["resched_slot"]] == "busy"

    kinds = dict(rows(db_path, "SELECT id, kind FROM booking_appointment_events"))
    assert kinds[ids["created_event"]] == "created"
    assert kinds[ids["confirmed_event"]] == "paid"
    assert kinds[ids["declined_event"]] == "cancelled"
    assert kinds[ids["requested_event"]] == "rescheduled"
    assert kinds[ids["decl_reminder_event"]] == "rescheduled"
    assert kinds[ids["client_reminder_event"]] == "reminder_client"
    assert ids["admin_reminder_event"] not in kinds

    defaults = rows(
        db_path,
        "SELECT prepayment_enabled, prepayment_amount, payment_hold_minutes,"
        " receipt_max_attempts FROM booking_settings",
    )
    assert defaults == [(0, 0, 30, 3)]


def test_migration_downgrade_restores_old_statuses(tmp_path) -> None:
    db_path = tmp_path / "booking-rollback.db"
    database_url = f"sqlite+aiosqlite:///{db_path}"
    config = config_for(database_url)
    create_core_stubs(db_path)
    command.upgrade(config, PREPAYMENT_REVISION)
    ids = {name: str(uuid4()) for name in ("assistant", "booked", "awaiting", "expired")}
    settings_id = str(uuid4())
    execute(
        db_path,
        "INSERT INTO booking_settings (id, assistant_id, timezone, slot_duration_minutes,"
        " work_days, work_start, work_end, breaks, horizon_days, prepayment_enabled,"
        " prepayment_amount, payment_details, payment_recipient, payment_hold_minutes,"
        " receipt_max_attempts, client_reminder_enabled, client_reminder_hours,"
        " auto_release_enabled, updated_at) VALUES"
        f" ('{settings_id}', '{ids['assistant']}', 'Asia/Tokyo', 30, '[]', '09:00', '18:00',"
        " '[]', 14, 1, 7500, 'карта 1234', 'Иванов Иван', 30, 3, 1, 24, 1,"
        " '2026-12-09 09:00:00')",
        "INSERT INTO booking_slots (id, assistant_id, starts_at, ends_at, status, source)"
        f" VALUES ('{uuid4()}', '{ids['assistant']}', '2026-12-09 11:00:00',"
        " '2026-12-09 11:00:00', 'held', 'grid')",
        "INSERT INTO booking_slots (id, assistant_id, starts_at, ends_at, status, source)"
        f" VALUES ('{uuid4()}', '{ids['assistant']}', '2026-12-09 12:00:00',"
        " '2026-12-09 12:00:00', 'busy', 'grid')",
    )
    slot_ids = rows(db_path, "SELECT id FROM booking_slots ORDER BY starts_at")
    for name, status, slot_id in (
        ("booked", "booked", slot_ids[0][0]),
        ("awaiting", "awaiting_payment", slot_ids[1][0]),
    ):
        execute(
            db_path,
            "INSERT INTO booking_appointments (id, assistant_id, slot_id, status,"
            " client_channel, client_external_id, client_name, created_at, updated_at)"
            f" VALUES ('{ids[name]}', '{ids['assistant']}', '{slot_id}', '{status}',"
            " 'telegram', '777001', 'Анна', '2026-12-09 09:00:00', '2026-12-09 09:00:00')",
        )
    execute(
        db_path,
        "INSERT INTO booking_appointment_events (id, appointment_id, kind, actor, payload,"
        f" created_at) VALUES ('{ids['expired']}', '{ids['booked']}', 'expired', 'system',"
        " '{}', '2026-12-09 09:30:00')",
    )

    command.downgrade(config, PREVIOUS_REVISION)

    assert "pending_reminder_minutes" in columns(db_path, "booking_settings")
    assert "pending_slot_id" in columns(db_path, "booking_appointments")
    assert "admin_reminded_at" in columns(db_path, "booking_appointments")
    assert "prepayment_enabled" not in columns(db_path, "booking_settings")
    assert "receipt_check" not in columns(db_path, "booking_appointments")

    statuses = dict(rows(db_path, "SELECT id, status FROM booking_appointments"))
    assert statuses[ids["booked"]] == "confirmed"
    assert statuses[ids["awaiting"]] == "pending"
    slot_statuses = dict(rows(db_path, "SELECT id, status FROM booking_slots"))
    assert "pending" in slot_statuses.values()
    # Событий, которых нет в прежней модели, после отката не остаётся.
    assert rows(db_path, "SELECT kind FROM booking_appointment_events") == []
    # Прежняя настройка напоминания возвращается со значением по умолчанию.
    assert rows(db_path, "SELECT pending_reminder_minutes FROM booking_settings") == [(30,)]


def seed_prepayment_data(db_path: Path) -> dict[str, str]:
    """Данные схемы 0004: предоплаченная запись, слот и журнал событий."""
    ids = {name: str(uuid4()) for name in ("assistant", "settings", "slot", "appointment")}
    execute(
        db_path,
        "INSERT INTO booking_settings (id, assistant_id, timezone, slot_duration_minutes,"
        " work_days, work_start, work_end, breaks, horizon_days, prepayment_enabled,"
        " prepayment_amount, payment_details, payment_recipient, payment_hold_minutes,"
        " receipt_max_attempts, client_reminder_enabled, client_reminder_hours,"
        " auto_release_enabled, updated_at) VALUES"
        f" ('{ids['settings']}', '{ids['assistant']}', 'Europe/Moscow', 60, '[]', '09:00',"
        " '18:00', '[]', 14, 1, 7500, 'карта 1234', 'Иванов Иван', 30, 3, 1, 24, 1,"
        " '2026-12-09 09:00:00')",
        "INSERT INTO booking_slots (id, assistant_id, starts_at, ends_at, status, source)"
        f" VALUES ('{ids['slot']}', '{ids['assistant']}', '2026-12-10 09:00:00',"
        " '2026-12-10 10:00:00', 'held', 'grid')",
        "INSERT INTO booking_appointments (id, assistant_id, slot_id, status, client_channel,"
        " client_external_id, client_name, client_contact, amount, payment_deadline,"
        " receipt_attempts, created_at, updated_at)"
        f" VALUES ('{ids['appointment']}', '{ids['assistant']}', '{ids['slot']}',"
        " 'awaiting_payment', 'telegram', '777001', 'Анна', '@anna', 7500,"
        " '2026-12-09 10:00:00', 1, '2026-12-09 09:00:00', '2026-12-09 09:00:00')",
    )
    return ids


def test_receipt_review_migration_roundtrip(tmp_path) -> None:
    """Миграция 0005: колонки ручного разбора появляются, данные не меняются."""
    db_path = tmp_path / "booking-review.db"
    database_url = f"sqlite+aiosqlite:///{db_path}"
    config = config_for(database_url)
    create_core_stubs(db_path)
    command.upgrade(config, PREPAYMENT_REVISION)
    ids = seed_prepayment_data(db_path)

    command.upgrade(config, "head")

    assert {"receipt_review", "receipt_failures"} <= columns(db_path, "booking_appointments")
    assert rows(
        db_path,
        "SELECT receipt_review, receipt_failures, status, amount, receipt_attempts"
        f" FROM booking_appointments WHERE id = '{ids['appointment']}'",
    ) == [(0, 0, "awaiting_payment", 7500, 1)]
    # Журнал прежних событий миграция не трогает.
    assert rows(db_path, "SELECT COUNT(*) FROM booking_appointment_events") == [(0,)]
    assert rows(db_path, "SELECT timezone, payment_details FROM booking_settings") == [
        ("Europe/Moscow", "карта 1234")
    ]

    command.downgrade(config, PREPAYMENT_REVISION)

    assert "receipt_review" not in columns(db_path, "booking_appointments")
    assert "receipt_failures" not in columns(db_path, "booking_appointments")
    assert rows(
        db_path,
        "SELECT status, amount, receipt_attempts FROM booking_appointments"
        f" WHERE id = '{ids['appointment']}'",
    ) == [("awaiting_payment", 7500, 1)]

    # Повторное обновление снова включает пометку со значением «не на проверке».
    command.upgrade(config, "head")
    assert rows(db_path, "SELECT receipt_review FROM booking_appointments") == [(0,)]
