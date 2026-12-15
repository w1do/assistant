"""Настройки внешней базы знаний ассистента.

Адрес rag-search, идентификатор проекта и зашифрованный API-ключ хранятся
на ассистенте; тумблер включает одновременный поиск с файловой базой знаний.

Revision ID: 0014_assistant_external_knowledge
Revises: 0013_messages_tool_context
Create Date: 2026-12-15 00:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0014_assistant_external_knowledge"
down_revision: str | None = "0013_messages_tool_context"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("assistants") as batch_op:
        batch_op.add_column(
            sa.Column(
                "external_kb_enabled",
                sa.Boolean(),
                nullable=False,
                server_default="false",
            )
        )
        batch_op.add_column(sa.Column("external_kb_url", sa.Text(), nullable=True))
        batch_op.add_column(
            sa.Column("external_kb_project_id", sa.String(length=128), nullable=True)
        )
        batch_op.add_column(sa.Column("external_kb_api_key_encrypted", sa.Text(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("assistants") as batch_op:
        batch_op.drop_column("external_kb_api_key_encrypted")
        batch_op.drop_column("external_kb_project_id")
        batch_op.drop_column("external_kb_url")
        batch_op.drop_column("external_kb_enabled")
