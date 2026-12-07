"""Триггерные слова сценария: детерминированный матчинг до LLM-классификатора.

Revision ID: 0006_scenario_triggers
Revises: 0005_scenario_limits
Create Date: 2026-12-06 00:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0006_scenario_triggers"
down_revision: str | None = "0005_scenario_limits"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "scenario",
        sa.Column("triggers", sa.JSON(), server_default=sa.text("'[]'"), nullable=False),
    )


def downgrade() -> None:
    op.drop_column("scenario", "triggers")
