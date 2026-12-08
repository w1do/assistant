"""Модуль «Записи»: расписание, слоты, заявки и журнал событий.

Что создаётся:

* `booking_settings` — расписание ассистента: таймзона, шаг слота, рабочие дни и
  часы, перерывы, горизонт, напоминания. Одна строка на ассистента.
* `booking_slots` — слот календаря со статусом free/pending/busy/closed и
  источником grid/manual. Пара (assistant_id, starts_at) уникальна: сетка не
  создаёт дубли, а гонка клиентов решается условным UPDATE по статусу.
* `booking_appointments` — заявка клиента: канал, внешний ID, контакт, статус и
  новый слот переноса (`pending_slot_id`).
* `booking_appointment_events` — журнал: кто и что сделал, включая напоминания.

Revision ID: 0001_booking
Revises:
Create Date: 2026-12-08 00:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0001_booking"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

slot_status = sa.Enum(
    "free",
    "pending",
    "busy",
    "closed",
    name="booking_slot_status",
    native_enum=False,
    length=16,
)
slot_source = sa.Enum(
    "grid",
    "manual",
    name="booking_slot_source",
    native_enum=False,
    length=16,
)
appointment_status = sa.Enum(
    "pending",
    "confirmed",
    "declined",
    "cancelled",
    "reschedule_pending",
    name="booking_appointment_status",
    native_enum=False,
    length=20,
)
event_kind = sa.Enum(
    "created",
    "confirmed",
    "declined",
    "cancelled",
    "reschedule_requested",
    "reschedule_confirmed",
    "reschedule_declined",
    "released",
    "reminder_admin",
    "reminder_client",
    name="booking_event_kind",
    native_enum=False,
    length=32,
)
event_actor = sa.Enum(
    "admin",
    "client",
    "system",
    name="booking_event_actor",
    native_enum=False,
    length=16,
)
dialog_channel = sa.Enum(
    "telegram",
    "api",
    "avito",
    "max",
    name="dialog_channel",
    native_enum=False,
    length=20,
)


def upgrade() -> None:
    op.create_table(
        "booking_settings",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("assistant_id", sa.Uuid(), nullable=False),
        sa.Column("timezone", sa.String(length=64), nullable=False, server_default="Europe/Moscow"),
        sa.Column("slot_duration_minutes", sa.Integer(), nullable=False, server_default="60"),
        sa.Column("work_days", sa.JSON(), nullable=False),
        sa.Column("work_start", sa.String(length=5), nullable=False, server_default="09:00"),
        sa.Column("work_end", sa.String(length=5), nullable=False, server_default="18:00"),
        sa.Column("breaks", sa.JSON(), nullable=False),
        sa.Column("horizon_days", sa.Integer(), nullable=False, server_default="14"),
        sa.Column("pending_reminder_minutes", sa.Integer(), nullable=False, server_default="30"),
        sa.Column(
            "client_reminder_enabled",
            sa.Boolean(),
            nullable=False,
            server_default=sa.true(),
        ),
        sa.Column("client_reminder_hours", sa.Integer(), nullable=False, server_default="24"),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["assistant_id"], ["assistants.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("assistant_id", name="uq_booking_settings_assistant_id"),
    )
    op.create_index("ix_booking_settings_assistant_id", "booking_settings", ["assistant_id"])

    op.create_table(
        "booking_slots",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("assistant_id", sa.Uuid(), nullable=False),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ends_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", slot_status, nullable=False, server_default="free"),
        sa.Column("source", slot_source, nullable=False, server_default="grid"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["assistant_id"], ["assistants.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("assistant_id", "starts_at", name="uq_booking_slots_assistant_start"),
    )
    op.create_index("ix_booking_slots_assistant_id", "booking_slots", ["assistant_id"])
    op.create_index("ix_booking_slots_starts_at", "booking_slots", ["starts_at"])

    op.create_table(
        "booking_appointments",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("assistant_id", sa.Uuid(), nullable=False),
        sa.Column("slot_id", sa.Uuid(), nullable=False),
        sa.Column("pending_slot_id", sa.Uuid(), nullable=True),
        sa.Column("status", appointment_status, nullable=False, server_default="pending"),
        sa.Column("client_channel", dialog_channel, nullable=False),
        sa.Column("client_external_id", sa.String(length=255), nullable=False),
        sa.Column("client_name", sa.String(length=255), nullable=False),
        sa.Column("client_contact", sa.String(length=255), nullable=True),
        sa.Column("comment", sa.Text(), nullable=True),
        sa.Column("admin_reminded_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("client_reminded_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["assistant_id"], ["assistants.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["slot_id"], ["booking_slots.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["pending_slot_id"], ["booking_slots.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_booking_appointments_assistant_id", "booking_appointments", ["assistant_id"]
    )
    op.create_index("ix_booking_appointments_slot_id", "booking_appointments", ["slot_id"])
    op.create_index("ix_booking_appointments_status", "booking_appointments", ["status"])
    op.create_index(
        "ix_booking_appointments_client_external_id",
        "booking_appointments",
        ["client_external_id"],
    )

    op.create_table(
        "booking_appointment_events",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("appointment_id", sa.Uuid(), nullable=False),
        sa.Column("kind", event_kind, nullable=False),
        sa.Column("actor", event_actor, nullable=False),
        sa.Column("actor_user_id", sa.Uuid(), nullable=True),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["appointment_id"], ["booking_appointments.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["actor_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_booking_appointment_events_appointment_id",
        "booking_appointment_events",
        ["appointment_id"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_booking_appointment_events_appointment_id",
        table_name="booking_appointment_events",
    )
    op.drop_table("booking_appointment_events")
    op.drop_index("ix_booking_appointments_client_external_id", table_name="booking_appointments")
    op.drop_index("ix_booking_appointments_status", table_name="booking_appointments")
    op.drop_index("ix_booking_appointments_slot_id", table_name="booking_appointments")
    op.drop_index("ix_booking_appointments_assistant_id", table_name="booking_appointments")
    op.drop_table("booking_appointments")
    op.drop_index("ix_booking_slots_starts_at", table_name="booking_slots")
    op.drop_index("ix_booking_slots_assistant_id", table_name="booking_slots")
    op.drop_table("booking_slots")
    op.drop_index("ix_booking_settings_assistant_id", table_name="booking_settings")
    op.drop_table("booking_settings")
