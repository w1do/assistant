"""Индекс created_at у обработанных вебхуков: ускорение очистки по сроку хранения.

Revision ID: 0017_processed_updates_created_idx
Revises: 0016_api_key_scopes
Create Date: 2026-12-18 00:00:00
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0017_processed_updates_created_idx"
down_revision: str | None = "0016_api_key_scopes"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

INDEX_NAME = "ix_processed_updates_created_at"


def upgrade() -> None:
    op.create_index(INDEX_NAME, "processed_updates", ["created_at"], unique=False)


def downgrade() -> None:
    op.drop_index(INDEX_NAME, table_name="processed_updates")
