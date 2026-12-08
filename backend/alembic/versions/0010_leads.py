"""Заявки ассистента: обращение из диалога или сценария и доставка карточки админам.

Что меняется:

* таблица `leads` — заявка клиента с контактом, услугой и удобным временем;
  `source` различает свободный диалог (`chat`) и сценарий (`scenario`),
  `details` хранит все прочие поля обращения.

Итог доставки карточки администраторам живёт в самой заявке: `delivery_status`
(`pending`, `delivered`, `partial`, `failed`, `no_admins`), `delivered_count`,
`delivery_errors` (список `{"chat_id", "error"}`) и `delivered_at`. Заявка остаётся
в панели, даже если Telegram не принял ни одной карточки.

Revision ID: 0010_leads
Revises: 0009_modules
Create Date: 2026-12-08 00:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0010_leads"
down_revision: str | None = "0009_modules"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

dialog_channel = sa.Enum(
    "telegram",
    "api",
    "avito",
    "max",
    name="dialog_channel",
    native_enum=False,
    length=20,
)
lead_source = sa.Enum("chat", "scenario", name="lead_source", native_enum=False, length=20)
lead_status = sa.Enum(
    "new",
    "confirmed",
    "declined",
    name="lead_status",
    native_enum=False,
    length=20,
)
lead_delivery_status = sa.Enum(
    "pending",
    "delivered",
    "partial",
    "failed",
    "no_admins",
    name="lead_delivery_status",
    native_enum=False,
    length=20,
)


def upgrade() -> None:
    op.create_table(
        "leads",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("assistant_id", sa.Uuid(), nullable=False),
        sa.Column("bot_user_id", sa.Uuid(), nullable=True),
        sa.Column("conversation_id", sa.Uuid(), nullable=True),
        sa.Column("channel", dialog_channel, nullable=False, server_default="telegram"),
        sa.Column("external_user_id", sa.String(length=255), nullable=False),
        sa.Column("source", lead_source, nullable=False, server_default="chat"),
        sa.Column("client_name", sa.String(length=255), nullable=True),
        sa.Column("contact", sa.String(length=255), nullable=True),
        sa.Column("service", sa.String(length=255), nullable=True),
        sa.Column("preferred_time", sa.String(length=255), nullable=True),
        sa.Column("comment", sa.Text(), nullable=True),
        sa.Column("details", sa.JSON(), nullable=False),
        sa.Column("status", lead_status, nullable=False, server_default="new"),
        sa.Column(
            "delivery_status", lead_delivery_status, nullable=False, server_default="pending"
        ),
        sa.Column("delivered_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("delivery_errors", sa.JSON(), nullable=False),
        sa.Column("decided_by", sa.BigInteger(), nullable=True),
        sa.Column("delivered_at", sa.DateTime(timezone=True), nullable=True),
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
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["assistant_id"], ["assistants.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["bot_user_id"], ["bot_users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["conversation_id"], ["conversations.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_leads_workspace_id", "leads", ["workspace_id"])
    op.create_index("ix_leads_assistant_id", "leads", ["assistant_id"])
    op.create_index("ix_leads_assistant_external", "leads", ["assistant_id", "external_user_id"])


def downgrade() -> None:
    op.drop_index("ix_leads_assistant_external", table_name="leads")
    op.drop_index("ix_leads_assistant_id", table_name="leads")
    op.drop_index("ix_leads_workspace_id", table_name="leads")
    op.drop_table("leads")
