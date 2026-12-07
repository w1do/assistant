"""Каналы истории, баланс аккаунта, промокоды, ключи API и журнал запросов.

Единая история: диалог определяется ассистентом, каналом и внешним идентификатором
пользователя. Существующие диалоги Telegram получают `channel = telegram`, а
`external_user_id` заполняется из `bot_users.telegram_user_id` (для снимков диалога и
журнала интентов — из `chat_id`): данные не теряются.

Revision ID: 0007_channels_billing_public_api
Revises: 0006_scenario_triggers
Create Date: 2026-12-07 00:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0007_channels_billing_public_api"
down_revision: str | None = "0006_scenario_triggers"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

dialog_channel = sa.Enum(
    "telegram",
    "api",
    "avito",
    "max",
    name="dialog_channel",
    native_enum=False,
    length=20,
)
request_status = sa.Enum(
    "pending",
    "succeeded",
    "failed",
    name="request_status",
    native_enum=False,
    length=20,
)
balance_transaction_kind = sa.Enum(
    "topup",
    "bonus",
    "charge",
    name="balance_transaction_kind",
    native_enum=False,
    length=20,
)
promo_code_kind = sa.Enum(
    "bonus",
    "discount",
    name="promo_code_kind",
    native_enum=False,
    length=20,
)

CONVERSATION_EXTERNAL_ID = sa.text(
    "UPDATE conversations SET external_user_id = ("
    "SELECT CAST(bot_users.telegram_user_id AS VARCHAR) FROM bot_users "
    "WHERE bot_users.id = conversations.bot_user_id)"
)
MESSAGE_EXTERNAL_ID = sa.text(
    "UPDATE messages SET external_user_id = ("
    "SELECT conversations.external_user_id FROM conversations "
    "WHERE conversations.id = messages.conversation_id)"
)
DIALOG_STATE_EXTERNAL_ID = sa.text(
    "UPDATE scenario_dialog_state SET external_user_id = CAST(chat_id AS VARCHAR)"
)
INTENT_LOG_EXTERNAL_ID = sa.text(
    "UPDATE intent_log SET external_user_id = CAST(chat_id AS VARCHAR)"
)
# Откат возвращает уникальность по чату: несколько диалогов одного чата в разных
# каналах схлопываются до самой свежей строки, иначе UNIQUE(assistant_id, chat_id) падает.
DIALOG_STATE_CHAT_DUPLICATES = sa.text(
    "DELETE FROM scenario_dialog_state WHERE id IN ("
    "SELECT id FROM ("
    "SELECT id, ROW_NUMBER() OVER ("
    "PARTITION BY assistant_id, chat_id ORDER BY updated_at DESC, id DESC"
    ") AS row_number FROM scenario_dialog_state"
    ") ranked WHERE row_number > 1)"
)


def upgrade() -> None:
    op.create_table(
        "billing_settings",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("request_price_minor", sa.Integer(), nullable=False),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.PrimaryKeyConstraint("id"),
    )

    op.create_table(
        "promo_codes",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("code", sa.String(length=64), nullable=False),
        sa.Column("kind", promo_code_kind, nullable=False),
        sa.Column("percent", sa.Integer(), nullable=False),
        sa.Column("discount_days", sa.Integer(), nullable=True),
        sa.Column("is_active", sa.Boolean(), server_default="true", nullable=False),
        sa.Column("created_by_id", sa.Uuid(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.ForeignKeyConstraint(["created_by_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_promo_codes_code", "promo_codes", ["code"], unique=True)

    op.create_table(
        "api_keys",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("assistant_id", sa.Uuid(), nullable=False),
        sa.Column("key_hash", sa.String(length=64), nullable=False),
        sa.Column("prefix", sa.String(length=16), nullable=False),
        sa.Column("last4", sa.String(length=8), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default="true", nullable=False),
        sa.Column("created_by_id", sa.Uuid(), nullable=True),
        sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.ForeignKeyConstraint(["assistant_id"], ["assistants.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["created_by_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_api_keys_assistant_id", "api_keys", ["assistant_id"])
    op.create_index("ix_api_keys_key_hash", "api_keys", ["key_hash"], unique=True)

    op.create_table(
        "request_logs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("assistant_id", sa.Uuid(), nullable=False),
        sa.Column("api_key_id", sa.Uuid(), nullable=True),
        sa.Column("channel", dialog_channel, nullable=False),
        sa.Column("external_user_id", sa.String(length=255), nullable=True),
        sa.Column("question", sa.Text(), nullable=False),
        sa.Column("answer", sa.Text(), nullable=True),
        sa.Column("response_payload", sa.JSON(), nullable=True),
        sa.Column("status", request_status, nullable=False),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("error_message", sa.String(length=500), nullable=True),
        sa.Column("scenario_id", sa.Uuid(), nullable=True),
        sa.Column("node_id", sa.String(length=64), nullable=True),
        sa.Column("is_fallback", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("duration_ms", sa.Integer(), nullable=True),
        sa.Column("base_price_minor", sa.Integer(), server_default="0", nullable=False),
        sa.Column("price_minor", sa.Integer(), server_default="0", nullable=False),
        sa.Column("charged_minor", sa.Integer(), server_default="0", nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.ForeignKeyConstraint(["api_key_id"], ["api_keys.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["assistant_id"], ["assistants.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["scenario_id"], ["scenario.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_request_logs_assistant_id", "request_logs", ["assistant_id"])
    op.create_index("ix_request_logs_workspace_id", "request_logs", ["workspace_id"])

    op.create_table(
        "balance_transactions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("kind", balance_transaction_kind, nullable=False),
        sa.Column("amount_minor", sa.Integer(), nullable=False),
        sa.Column("balance_after_minor", sa.Integer(), nullable=False),
        sa.Column("base_price_minor", sa.Integer(), nullable=True),
        sa.Column("price_minor", sa.Integer(), nullable=True),
        sa.Column("promo_code_id", sa.Uuid(), nullable=True),
        sa.Column("request_log_id", sa.Uuid(), nullable=True),
        sa.Column("comment", sa.String(length=255), nullable=True),
        sa.Column("created_by_id", sa.Uuid(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.ForeignKeyConstraint(["created_by_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["promo_code_id"], ["promo_codes.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["request_log_id"], ["request_logs.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_balance_transactions_workspace_id", "balance_transactions", ["workspace_id"]
    )

    # Единая история по каналам: старые записи остаются диалогами Telegram.
    op.add_column(
        "conversations",
        sa.Column("channel", dialog_channel, server_default="telegram", nullable=False),
    )
    op.add_column("conversations", sa.Column("external_user_id", sa.String(length=255)))
    op.execute(CONVERSATION_EXTERNAL_ID)
    with op.batch_alter_table("conversations") as batch:
        batch.alter_column("bot_user_id", nullable=True)
        batch.create_unique_constraint(
            "uq_conversations_dialog", ["assistant_id", "channel", "external_user_id"]
        )

    op.add_column(
        "messages",
        sa.Column("channel", dialog_channel, server_default="telegram", nullable=False),
    )
    op.add_column("messages", sa.Column("external_user_id", sa.String(length=255)))
    op.execute(MESSAGE_EXTERNAL_ID)

    op.add_column(
        "scenario_dialog_state",
        sa.Column("channel", dialog_channel, server_default="telegram", nullable=False),
    )
    op.add_column("scenario_dialog_state", sa.Column("external_user_id", sa.String(length=255)))
    op.execute(DIALOG_STATE_EXTERNAL_ID)
    with op.batch_alter_table("scenario_dialog_state") as batch:
        batch.alter_column("external_user_id", nullable=False)
        batch.alter_column("chat_id", nullable=True)
        batch.drop_constraint("uq_scenario_dialog_state_chat", type_="unique")
        batch.create_unique_constraint(
            "uq_scenario_dialog_state_dialog", ["assistant_id", "channel", "external_user_id"]
        )

    op.add_column(
        "intent_log",
        sa.Column("channel", dialog_channel, server_default="telegram", nullable=False),
    )
    op.add_column("intent_log", sa.Column("external_user_id", sa.String(length=255)))
    op.execute(INTENT_LOG_EXTERNAL_ID)
    with op.batch_alter_table("intent_log") as batch:
        batch.alter_column("chat_id", nullable=True)

    # Баланс аккаунта и действующая скидка на стоимость запроса.
    op.add_column(
        "workspaces", sa.Column("balance_minor", sa.Integer(), server_default="0", nullable=False)
    )
    op.add_column("workspaces", sa.Column("discount_promo_code_id", sa.Uuid(), nullable=True))
    op.add_column("workspaces", sa.Column("discount_until", sa.DateTime(timezone=True)))
    with op.batch_alter_table("workspaces") as batch:
        batch.create_foreign_key(
            "fk_workspaces_discount_promo_code",
            "promo_codes",
            ["discount_promo_code_id"],
            ["id"],
            ondelete="SET NULL",
        )


def downgrade() -> None:
    # API-диалоги и задачи не представимы в схеме до 0007: при откате они удаляются.
    op.execute(sa.text("DELETE FROM conversations WHERE bot_user_id IS NULL"))
    op.execute(sa.text("DELETE FROM scenario_dialog_state WHERE chat_id IS NULL"))
    op.execute(sa.text("DELETE FROM intent_log WHERE chat_id IS NULL"))
    op.execute(DIALOG_STATE_CHAT_DUPLICATES)

    with op.batch_alter_table("workspaces") as batch:
        batch.drop_constraint("fk_workspaces_discount_promo_code", type_="foreignkey")
    op.drop_column("workspaces", "discount_until")
    op.drop_column("workspaces", "discount_promo_code_id")
    op.drop_column("workspaces", "balance_minor")

    with op.batch_alter_table("intent_log") as batch:
        batch.alter_column("chat_id", nullable=False)
    op.drop_column("intent_log", "external_user_id")
    op.drop_column("intent_log", "channel")

    with op.batch_alter_table("scenario_dialog_state") as batch:
        batch.drop_constraint("uq_scenario_dialog_state_dialog", type_="unique")
        batch.create_unique_constraint("uq_scenario_dialog_state_chat", ["assistant_id", "chat_id"])
        batch.alter_column("chat_id", nullable=False)
        batch.drop_column("external_user_id")
        batch.drop_column("channel")

    op.drop_column("messages", "external_user_id")
    op.drop_column("messages", "channel")

    with op.batch_alter_table("conversations") as batch:
        batch.drop_constraint("uq_conversations_dialog", type_="unique")
        batch.alter_column("bot_user_id", nullable=False)
    op.drop_column("conversations", "external_user_id")
    op.drop_column("conversations", "channel")

    op.drop_index("ix_balance_transactions_workspace_id", table_name="balance_transactions")
    op.drop_table("balance_transactions")
    op.drop_index("ix_request_logs_workspace_id", table_name="request_logs")
    op.drop_index("ix_request_logs_assistant_id", table_name="request_logs")
    op.drop_table("request_logs")
    op.drop_index("ix_api_keys_key_hash", table_name="api_keys")
    op.drop_index("ix_api_keys_assistant_id", table_name="api_keys")
    op.drop_table("api_keys")
    op.drop_index("ix_promo_codes_code", table_name="promo_codes")
    op.drop_table("promo_codes")
    op.drop_table("billing_settings")
