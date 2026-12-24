"""Настройки LLM уровня Workspace: чат, эмбеддинги и сигнатура индекса.

Revision ID: 0018_workspace_llm_settings
Revises: 0017_processed_updates_idx
Create Date: 2026-12-24 00:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0018_workspace_llm_settings"
down_revision: str | None = "0017_processed_updates_idx"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

COLUMNS: list[tuple[str, sa.types.TypeEngine]] = [
    ("llm_chat_base_url", sa.String(500)),
    ("llm_chat_model", sa.String(200)),
    ("llm_chat_api_key_encrypted", sa.Text()),
    ("llm_embedding_provider", sa.String(20)),
    ("llm_embedding_base_url", sa.String(500)),
    ("llm_embedding_model", sa.String(200)),
    ("llm_embedding_api_key_encrypted", sa.Text()),
    ("embedding_index_signature", sa.String(1000)),
    ("embedding_index_model", sa.String(200)),
    ("embedding_index_dim", sa.Integer()),
]


def upgrade() -> None:
    for name, column_type in COLUMNS:
        op.add_column("workspaces", sa.Column(name, column_type, nullable=True))


def downgrade() -> None:
    for name, _ in reversed(COLUMNS):
        op.drop_column("workspaces", name)
