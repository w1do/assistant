"""Конструктор сценариев ответов: сценарии, версии, активации, состояние диалога и intent_log.

Revision ID: 0004_scenario_builder
Revises: 0003_dialogues_engagement
Create Date: 2025-01-04 00:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004_scenario_builder"
down_revision: str | None = "0003_dialogues_engagement"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

scenario_status = sa.Enum(
    "draft", "published", name="scenario_status", native_enum=False, length=20
)


def upgrade() -> None:
    op.create_table(
        "scenario",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("status", scenario_status, server_default="draft", nullable=False),
        sa.Column("current_version", sa.Integer(), server_default="0", nullable=False),
        sa.Column("priority", sa.Integer(), server_default="0", nullable=False),
        sa.Column("draft_graph", sa.JSON(), nullable=True),
        sa.Column("created_by_id", sa.Uuid(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["created_by_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_scenario_workspace_id", "scenario", ["workspace_id"])

    op.create_table(
        "scenario_version",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("scenario_id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column("graph", sa.JSON(), nullable=False),
        sa.Column("created_by_id", sa.Uuid(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.ForeignKeyConstraint(["scenario_id"], ["scenario.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["created_by_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("scenario_id", "version_number", name="uq_scenario_version_number"),
    )
    op.create_index("ix_scenario_version_scenario_id", "scenario_version", ["scenario_id"])
    op.create_index("ix_scenario_version_workspace_id", "scenario_version", ["workspace_id"])

    op.create_table(
        "scenario_activation",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("assistant_id", sa.Uuid(), nullable=False),
        sa.Column("scenario_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.Integer(), server_default="0", nullable=False),
        sa.Column("is_enabled", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["assistant_id"], ["assistants.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["scenario_id"], ["scenario.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("assistant_id", "scenario_id", name="uq_scenario_activation_pair"),
    )
    op.create_index("ix_scenario_activation_workspace_id", "scenario_activation", ["workspace_id"])
    op.create_index("ix_scenario_activation_assistant_id", "scenario_activation", ["assistant_id"])
    op.create_index("ix_scenario_activation_scenario_id", "scenario_activation", ["scenario_id"])

    op.create_table(
        "scenario_dialog_state",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("assistant_id", sa.Uuid(), nullable=False),
        sa.Column("scenario_id", sa.Uuid(), nullable=True),
        sa.Column("chat_id", sa.BigInteger(), nullable=False),
        sa.Column("current_node_id", sa.String(length=64), nullable=True),
        sa.Column("awaiting_input", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("collected_fields", sa.JSON(), server_default=sa.text("'{}'"), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["assistant_id"], ["assistants.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["scenario_id"], ["scenario.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("assistant_id", "chat_id", name="uq_scenario_dialog_state_chat"),
    )
    op.create_index(
        "ix_scenario_dialog_state_workspace_id", "scenario_dialog_state", ["workspace_id"]
    )
    op.create_index(
        "ix_scenario_dialog_state_assistant_id", "scenario_dialog_state", ["assistant_id"]
    )

    op.create_table(
        "intent_log",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("assistant_id", sa.Uuid(), nullable=False),
        sa.Column("scenario_id", sa.Uuid(), nullable=True),
        sa.Column("chat_id", sa.BigInteger(), nullable=False),
        sa.Column("intent", sa.String(length=255), nullable=False),
        sa.Column("confidence", sa.Float(), server_default="0", nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["assistant_id"], ["assistants.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["scenario_id"], ["scenario.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_intent_log_workspace_id", "intent_log", ["workspace_id"])
    op.create_index("ix_intent_log_assistant_id", "intent_log", ["assistant_id"])
    op.create_index("ix_intent_log_assistant_created", "intent_log", ["assistant_id", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_intent_log_assistant_created", table_name="intent_log")
    op.drop_index("ix_intent_log_assistant_id", table_name="intent_log")
    op.drop_index("ix_intent_log_workspace_id", table_name="intent_log")
    op.drop_table("intent_log")
    op.drop_index("ix_scenario_dialog_state_assistant_id", table_name="scenario_dialog_state")
    op.drop_index("ix_scenario_dialog_state_workspace_id", table_name="scenario_dialog_state")
    op.drop_table("scenario_dialog_state")
    op.drop_index("ix_scenario_activation_scenario_id", table_name="scenario_activation")
    op.drop_index("ix_scenario_activation_assistant_id", table_name="scenario_activation")
    op.drop_index("ix_scenario_activation_workspace_id", table_name="scenario_activation")
    op.drop_table("scenario_activation")
    op.drop_index("ix_scenario_version_workspace_id", table_name="scenario_version")
    op.drop_index("ix_scenario_version_scenario_id", table_name="scenario_version")
    op.drop_table("scenario_version")
    op.drop_index("ix_scenario_workspace_id", table_name="scenario")
    op.drop_table("scenario")
