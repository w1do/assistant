"""Ассистенты, документы базы знаний и токены подтверждения email.

Revision ID: 0002_assistants_knowledge
Revises: 0001_initial
Create Date: 2025-01-02 00:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002_assistants_knowledge"
down_revision: str | None = "0001_initial"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

assistant_tone = sa.Enum(
    "friendly", "formal", "neutral", "playful", name="assistant_tone", native_enum=False, length=20
)
assistant_language = sa.Enum(
    "ru", "en", "auto", name="assistant_language", native_enum=False, length=10
)
webhook_status = sa.Enum("none", "ok", "error", name="webhook_status", native_enum=False, length=10)
document_status = sa.Enum(
    "uploaded",
    "processing",
    "ready",
    "error",
    name="document_status",
    native_enum=False,
    length=20,
)


def upgrade() -> None:
    op.create_table(
        "assistants",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("avatar_url", sa.String(length=500), nullable=True),
        sa.Column("bot_token_encrypted", sa.Text(), nullable=True),
        sa.Column("bot_username", sa.String(length=64), nullable=True),
        sa.Column("telegram_bot_id", sa.BigInteger(), nullable=True),
        sa.Column("admin_ids", sa.JSON(), server_default=sa.text("'[]'"), nullable=False),
        sa.Column("system_prompt", sa.Text(), server_default="", nullable=False),
        sa.Column("tone", assistant_tone, server_default="neutral", nullable=False),
        sa.Column("language", assistant_language, server_default="auto", nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("webhook_secret", sa.String(length=64), server_default="", nullable=False),
        sa.Column("webhook_status", webhook_status, server_default="none", nullable=False),
        sa.Column("webhook_error", sa.String(length=500), nullable=True),
        sa.Column("reactivation_enabled", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("reactivation_days", sa.Integer(), server_default="14", nullable=False),
        sa.Column("reactivation_text", sa.Text(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_assistants_workspace_id", "assistants", ["workspace_id"])
    op.create_index("ix_assistants_telegram_bot_id", "assistants", ["telegram_bot_id"], unique=True)

    op.create_table(
        "documents",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("assistant_id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("filename", sa.String(length=255), nullable=False),
        sa.Column("content_type", sa.String(length=128), server_default="", nullable=False),
        sa.Column("ext", sa.String(length=10), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("status", document_status, server_default="uploaded", nullable=False),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("chunks_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("progress", sa.Integer(), server_default="0", nullable=False),
        sa.Column("storage_path", sa.String(length=500), nullable=False),
        sa.Column("uploaded_by_id", sa.Uuid(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.ForeignKeyConstraint(["assistant_id"], ["assistants.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["uploaded_by_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_documents_assistant_id", "documents", ["assistant_id"])
    op.create_index("ix_documents_workspace_id", "documents", ["workspace_id"])

    op.create_table(
        "email_confirmation_tokens",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_email_confirmation_tokens_user_id", "email_confirmation_tokens", ["user_id"]
    )
    op.create_index(
        "ix_email_confirmation_tokens_token_hash",
        "email_confirmation_tokens",
        ["token_hash"],
        unique=True,
    )


def downgrade() -> None:
    op.drop_index("ix_email_confirmation_tokens_token_hash", table_name="email_confirmation_tokens")
    op.drop_index("ix_email_confirmation_tokens_user_id", table_name="email_confirmation_tokens")
    op.drop_table("email_confirmation_tokens")
    op.drop_index("ix_documents_workspace_id", table_name="documents")
    op.drop_index("ix_documents_assistant_id", table_name="documents")
    op.drop_table("documents")
    op.drop_index("ix_assistants_telegram_bot_id", table_name="assistants")
    op.drop_index("ix_assistants_workspace_id", table_name="assistants")
    op.drop_table("assistants")
