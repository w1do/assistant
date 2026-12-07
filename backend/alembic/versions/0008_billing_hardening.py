"""Биллинг-харденинг: лимиты и срок промокодов, погашения, идемпотентность и ключи API.

Что меняется:

* `assistants.api_enabled` — флаг доступа ассистента через публичный API.
* `promo_codes` получает срок действия, лимит погашений и счётчик погашений; таблица
  `promo_redemptions` фиксирует, что код уже использован аккаунтом.
* `balance_transactions.idempotency_key` и частичный уникальный индекс делают повтор
  пополнения безопасным; частичный уникальный индекс по `request_log_id` запрещает
  второе списание за одну задачу.
* `api_keys` — частичный уникальный индекс: не больше одного активного ключа на
  ассистента; перед его созданием лишние активные ключи деактивируются.
* Статус задачи `request_logs.status` хранится как `VARCHAR(20)` без CHECK-ограничения,
  поэтому значение `processing` в схеме ничего менять не нужно.

Revision ID: 0008_billing_hardening
Revises: 0007_channels_billing_public_api
Create Date: 2026-12-07 00:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0008_billing_hardening"
down_revision: str | None = "0007_channels_billing_public_api"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Оставляем самый новый активный ключ ассистента, остальные отзываем.
DEACTIVATE_DUPLICATE_API_KEYS = sa.text(
    "UPDATE api_keys SET is_active = false, revoked_at = CURRENT_TIMESTAMP "
    "WHERE is_active = true AND id NOT IN ("
    "SELECT id FROM ("
    "SELECT id, ROW_NUMBER() OVER ("
    "PARTITION BY assistant_id ORDER BY created_at DESC, id DESC"
    ") AS row_number FROM api_keys WHERE is_active = true"
    ") ranked WHERE row_number = 1)"
)

BALANCE_IDEMPOTENCY_INDEX = "uq_balance_transactions_idempotency_key"
BALANCE_CHARGE_INDEX = "uq_balance_transactions_charge_request_log"
API_KEY_ACTIVE_INDEX = "uq_api_keys_active_per_assistant"
PROMO_MAX_REDEMPTIONS_CHECK = "ck_promo_codes_max_redemptions"

# Дубли списаний не дадут создать частичный уникальный индекс по request_log_id.
FIND_DUPLICATE_CHARGES = sa.text(
    "SELECT request_log_id, COUNT(*) AS charges FROM balance_transactions"
    " WHERE kind = 'charge' AND request_log_id IS NOT NULL"
    " GROUP BY request_log_id HAVING COUNT(*) > 1 ORDER BY request_log_id"
)


def _assert_unique_charges_per_request_log() -> None:
    """Останавливает миграцию, если за одну задачу списано больше одного раза.

    Лишние транзакции нельзя удалить без пересчёта баланса, поэтому миграция падает
    со списком проблемных `request_log_id` и просит разобраться с дублями вручную.
    """
    duplicates = [str(row[0]) for row in op.get_bind().execute(FIND_DUPLICATE_CHARGES)]
    if not duplicates:
        return
    raise RuntimeError(
        "Найдены дубли списаний (kind='charge') по request_log_id: "
        + ", ".join(duplicates)
        + ". Удалите лишние balance_transactions и повторите миграцию."
    )


def upgrade() -> None:
    op.add_column(
        "assistants",
        sa.Column("api_enabled", sa.Boolean(), server_default="true", nullable=False),
    )

    # Batch нужен ради CHECK-ограничения: SQLite не умеет ALTER TABLE ADD CONSTRAINT.
    with op.batch_alter_table("promo_codes") as batch:
        batch.add_column(sa.Column("expires_at", sa.DateTime(timezone=True)))
        batch.add_column(sa.Column("max_redemptions", sa.Integer()))
        batch.add_column(
            sa.Column("redemptions_count", sa.Integer(), server_default="0", nullable=False)
        )
        batch.create_check_constraint(
            PROMO_MAX_REDEMPTIONS_CHECK,
            "max_redemptions IS NULL OR max_redemptions >= 1",
        )

    op.create_table(
        "promo_redemptions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("promo_code_id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.ForeignKeyConstraint(["promo_code_id"], ["promo_codes.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("promo_code_id", "workspace_id", name="uq_promo_redemptions_workspace"),
    )
    op.create_index("ix_promo_redemptions_promo_code_id", "promo_redemptions", ["promo_code_id"])

    op.add_column("balance_transactions", sa.Column("idempotency_key", sa.String(length=128)))
    op.create_index(
        BALANCE_IDEMPOTENCY_INDEX,
        "balance_transactions",
        ["idempotency_key"],
        unique=True,
        postgresql_where=sa.text("idempotency_key IS NOT NULL"),
        sqlite_where=sa.text("idempotency_key IS NOT NULL"),
    )
    _assert_unique_charges_per_request_log()
    op.create_index(
        BALANCE_CHARGE_INDEX,
        "balance_transactions",
        ["request_log_id"],
        unique=True,
        postgresql_where=sa.text("kind = 'charge'"),
        sqlite_where=sa.text("kind = 'charge'"),
    )

    op.execute(DEACTIVATE_DUPLICATE_API_KEYS)
    op.create_index(
        API_KEY_ACTIVE_INDEX,
        "api_keys",
        ["assistant_id"],
        unique=True,
        postgresql_where=sa.text("is_active"),
        sqlite_where=sa.text("is_active"),
    )


def downgrade() -> None:
    op.drop_index(API_KEY_ACTIVE_INDEX, table_name="api_keys")
    op.drop_index(BALANCE_CHARGE_INDEX, table_name="balance_transactions")
    op.drop_index(BALANCE_IDEMPOTENCY_INDEX, table_name="balance_transactions")
    op.drop_column("balance_transactions", "idempotency_key")

    op.drop_index("ix_promo_redemptions_promo_code_id", table_name="promo_redemptions")
    op.drop_table("promo_redemptions")

    with op.batch_alter_table("promo_codes") as batch:
        batch.drop_constraint(PROMO_MAX_REDEMPTIONS_CHECK, type_="check")
        batch.drop_column("redemptions_count")
        batch.drop_column("max_redemptions")
        batch.drop_column("expires_at")

    op.drop_column("assistants", "api_enabled")
