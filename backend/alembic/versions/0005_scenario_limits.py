"""Лимиты сценариев: read-only сверх тарифа и учёт AI-генераций.

Revision ID: 0005_scenario_limits
Revises: 0004_scenario_builder
Create Date: 2026-12-06 00:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005_scenario_limits"
down_revision: str | None = "0004_scenario_builder"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "scenario",
        sa.Column("is_read_only", sa.Boolean(), server_default=sa.false(), nullable=False),
    )

    op.create_table(
        "scenario_generation",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("scenario_id", sa.Uuid(), nullable=True),
        sa.Column("created_by_id", sa.Uuid(), nullable=True),
        sa.Column("prompt", sa.String(length=2000), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["scenario_id"], ["scenario.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["created_by_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_scenario_generation_workspace_id", "scenario_generation", ["workspace_id"])
    op.create_index(
        "ix_scenario_generation_workspace_created",
        "scenario_generation",
        ["workspace_id", "created_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_scenario_generation_workspace_created", table_name="scenario_generation")
    op.drop_index("ix_scenario_generation_workspace_id", table_name="scenario_generation")
    op.drop_table("scenario_generation")
    op.drop_column("scenario", "is_read_only")
