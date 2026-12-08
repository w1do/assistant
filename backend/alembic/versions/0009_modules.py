"""Модульная система: установленные модули и включения у ассистентов.

Что меняется:

* `installed_modules` — модуль установлен на проект целиком: версия, источник
  (local/gitlab), статус installing/installed/failed/uninstalled и текст ошибки.
  Уникальность пары workspace + module_key.
* `assistant_modules` — тумблер модуля у конкретного ассистента и его настройки.
  Выключение и удаление модуля с проекта строки не удаляют: данные модуля живут
  в его собственных таблицах.

Таблицы модулей создаются миграциями самих модулей в отдельных таблицах версий
`alembic_version_<key>`, поэтому откат этой ревизии их не трогает.

Revision ID: 0009_modules
Revises: 0008_billing_hardening
Create Date: 2026-12-08 00:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0009_modules"
down_revision: str | None = "0008_billing_hardening"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "installed_modules",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("module_key", sa.String(length=64), nullable=False),
        sa.Column("version", sa.String(length=32), nullable=False),
        sa.Column("source", sa.String(length=16), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("error", sa.String(length=500), nullable=True),
        sa.Column(
            "installed_at",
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
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "workspace_id", "module_key", name="uq_installed_modules_workspace_key"
        ),
    )
    op.create_index("ix_installed_modules_workspace_id", "installed_modules", ["workspace_id"])
    op.create_table(
        "assistant_modules",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("assistant_id", sa.Uuid(), nullable=False),
        sa.Column("module_key", sa.String(length=64), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("settings", sa.JSON(), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["assistant_id"], ["assistants.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "assistant_id", "module_key", name="uq_assistant_modules_assistant_key"
        ),
    )
    op.create_index("ix_assistant_modules_assistant_id", "assistant_modules", ["assistant_id"])


def downgrade() -> None:
    op.drop_index("ix_assistant_modules_assistant_id", table_name="assistant_modules")
    op.drop_table("assistant_modules")
    op.drop_index("ix_installed_modules_workspace_id", table_name="installed_modules")
    op.drop_table("installed_modules")
