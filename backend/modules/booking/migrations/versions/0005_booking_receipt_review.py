"""Модуль «Записи»: ручная проверка чека как исключение.

Что меняется:

* `booking_appointments.receipt_review` — пометка «чек ждёт ручного разбора». Ставится,
  только когда автоматические пути исчерпаны: vision-модели не ответили повторно или
  файл не читается после нескольких попыток. Запись при этом остаётся
  `awaiting_payment`, слот — `held`, срок оплаты тот же, поэтому ручной разбор
  ограничен `payment_deadline`.
* `booking_appointments.receipt_failures` — сколько раз проверку чека не удалось
  выполнить подряд (попытка клиента при этом не тратится). Второй сбой подряд
  переводит проверку в ручной разбор, поэтому счётчик живёт в своей колонке, а не в
  тексте причины.

Новые значения журнала (`receipt_needs_review`, `receipt_accepted_manually`) — это
`VARCHAR(32)` без проверки значений в базе, DDL для них не нужен. Данные прежних
записей миграция не меняет: у них `receipt_review = false` и `receipt_failures = 0`,
то есть автоматическая проверка работает как раньше.

Revision ID: 0005_booking_receipt_review
Revises: 0004_booking_prepayment
Create Date: 2026-12-09 18:30:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005_booking_receipt_review"
down_revision: str | None = "0004_booking_prepayment"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

APPOINTMENTS_TABLE = "booking_appointments"


def upgrade() -> None:
    op.add_column(
        APPOINTMENTS_TABLE,
        sa.Column("receipt_failures", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column(
        APPOINTMENTS_TABLE,
        sa.Column("receipt_review", sa.Boolean(), nullable=False, server_default=sa.false()),
    )


def downgrade() -> None:
    op.drop_column(APPOINTMENTS_TABLE, "receipt_review")
    op.drop_column(APPOINTMENTS_TABLE, "receipt_failures")
