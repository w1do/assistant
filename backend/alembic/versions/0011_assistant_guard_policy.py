"""Страховка ассистента: строгий режим, тема и запретные темы, журнал срабатываний.

Что меняется:

* `assistants.strict_mode` — строгая политика включена по умолчанию; выключение
  возвращает прежнее свободное поведение;
* `assistants.topic_scope` — тема ассистента, вне которой он не отвечает;
* `assistants.blocked_topics` — свои запретные темы (пустой список означает
  дефолтный набор из `chat/guard_in.py`);
* таблица `guard_events` — срабатывания на входе (`in`) и на ответе модели (`out`)
  с причиной и коротким фрагментом для разбора в панели.

Revision ID: 0011_assistant_guard_policy
Revises: 0010_leads
Create Date: 2026-12-08 00:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0011_assistant_guard_policy"
down_revision: str | None = "0010_leads"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "assistants",
        sa.Column("strict_mode", sa.Boolean(), nullable=False, server_default="true"),
    )
    op.add_column("assistants", sa.Column("topic_scope", sa.String(length=500), nullable=True))
    op.add_column(
        "assistants",
        sa.Column("blocked_topics", sa.JSON(), nullable=False, server_default="[]"),
    )
    op.create_table(
        "guard_events",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("assistant_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(length=8), nullable=False),
        sa.Column("reason", sa.String(length=64), nullable=False),
        sa.Column("snippet", sa.String(length=500), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["assistant_id"], ["assistants.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_guard_events_assistant_id", "guard_events", ["assistant_id"])


def downgrade() -> None:
    op.drop_index("ix_guard_events_assistant_id", table_name="guard_events")
    op.drop_table("guard_events")
    op.drop_column("assistants", "blocked_topics")
    op.drop_column("assistants", "topic_scope")
    op.drop_column("assistants", "strict_mode")
