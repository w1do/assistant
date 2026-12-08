"""Модуль «Записи»: диалог записи в боте (шаг, выбранный слот, имя и телефон).

Слот по-прежнему не резервируется до подтверждения: заявка создаётся атомарно на
шаге подтверждения, а диалог живёт отдельной строкой на канал и клиента.

Revision ID: 0002_booking_dialogs
Revises: 0001_booking
Create Date: 2026-12-08 00:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002_booking_dialogs"
down_revision: str | None = "0001_booking"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

dialog_step = sa.Enum(
    "name",
    "phone",
    "comment",
    name="booking_dialog_step",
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
        "booking_dialogs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("assistant_id", sa.Uuid(), nullable=False),
        sa.Column("channel", dialog_channel, nullable=False),
        sa.Column("external_user_id", sa.String(length=255), nullable=False),
        sa.Column("chat_id", sa.BigInteger(), nullable=True),
        sa.Column("slot_id", sa.Uuid(), nullable=False),
        sa.Column("step", dialog_step, nullable=False, server_default="name"),
        sa.Column("ask_comment", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("client_name", sa.String(length=255), nullable=True),
        sa.Column("client_contact", sa.String(length=255), nullable=True),
        sa.Column("comment", sa.Text(), nullable=True),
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
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "assistant_id", "channel", "external_user_id", name="uq_booking_dialogs_dialog"
        ),
    )
    op.create_index("ix_booking_dialogs_assistant_id", "booking_dialogs", ["assistant_id"])


def downgrade() -> None:
    op.drop_index("ix_booking_dialogs_assistant_id", table_name="booking_dialogs")
    op.drop_table("booking_dialogs")
