"""Права ключей API: какие действия разрешены ключу ассистента.

Существующие ключи получают полный набор прав, чтобы их интеграции
продолжили работать после обновления.

Revision ID: 0016_api_key_scopes
Revises: 0015_audit_log
Create Date: 2026-12-17 00:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0016_api_key_scopes"
down_revision: str | None = "0015_audit_log"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

DEFAULT_SCOPES_JSON = '["query", "tasks", "task_status", "modules"]'


def upgrade() -> None:
    op.add_column(
        "api_keys",
        sa.Column("scopes", sa.JSON(), nullable=False, server_default=DEFAULT_SCOPES_JSON),
    )


def downgrade() -> None:
    op.drop_column("api_keys", "scopes")
