"""Результаты инструментов в истории сообщений.

Модель на следующем сообщении видит `slot_id` и другие данные прошлого вызова
инструмента, а не только текст ответа. Повторный вызов подбора окна после выбора
клиента больше не нужен.

Revision ID: 0013_messages_tool_context
Revises: 0012_leads_without_confirmation
Create Date: 2026-12-15 00:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0013_messages_tool_context"
down_revision: str | None = "0012_leads_without_confirmation"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("messages", sa.Column("tool_context", sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column("messages", "tool_context")
