"""Модуль «Записи»: предоплата и проверка чека вместо решения администратора.

Что меняется:

* `booking_settings` — предоплата: включение, сумма, реквизиты, получатель, срок
  удержания слота и число попыток на чек. Настройка напоминания админу
  (`pending_reminder_minutes`) удаляется: напоминать не о чем.
* `booking_slots` — статус `pending` (ждал решения) заменён на `held` (ждёт
  оплаты); занятость старых ожиданий переносится в `busy`.
* `booking_appointments` — статусы `awaiting_payment|booked|completed|cancelled|expired`:
  ожидание решения и принятая заявка становятся боевой записью, отказ — снятой
  записью. Новые поля: снимок суммы, срок оплаты, факт оплаты, попытки и разбор
  чека, `file_unique_id` чека для антидубля. `pending_slot_id` и отметка
  напоминания администратору удаляются: перенос держится одним слотом, а
  напоминать о заявке больше некому.
* `booking_appointment_events` — события решения (`confirmed`, `declined`,
  `reschedule_*`, `reminder_admin`) заменены оплатой и переносом.

Значение `completed` есть в модели с 0001, но не в списках enum той ревизии:
перечисление создаётся как VARCHAR (`native_enum=False`), проверки значений в базе
нет, поэтому дрейф списка данных не ломает. Серверный default статуса заявки
переезжает с `pending` на `booked`: без предоплаты новая заявка сразу боевая.

Revision ID: 0004_booking_prepayment
Revises: 0003_booking_auto_release
Create Date: 2026-12-09 00:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004_booking_prepayment"
down_revision: str | None = "0003_booking_auto_release"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

RECEIPT_INDEX = "ix_booking_appointments_receipt_file_unique_id"
APPOINTMENTS_TABLE = "booking_appointments"


def appointments_table(
    *, with_pending_slot: bool, with_admin_reminder: bool, status_default: str
) -> sa.Table:
    """Описание таблицы заявок для пересоздания на SQLite.

    Пересоздание нужно из-за `pending_slot_id` во внешнем ключе (SQLite такой
    DROP COLUMN не умеет). Рефлексия тут не годится: она смотрит в `assistants`,
    которой в базе модульных миграций может не быть.
    """
    columns = [
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "assistant_id",
            sa.Uuid(),
            sa.ForeignKey("assistants.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "slot_id",
            sa.Uuid(),
            sa.ForeignKey("booking_slots.id", ondelete="CASCADE"),
            nullable=False,
        ),
    ]
    if with_pending_slot:
        columns.append(
            sa.Column(
                "pending_slot_id",
                sa.Uuid(),
                sa.ForeignKey("booking_slots.id", ondelete="SET NULL"),
                nullable=True,
            )
        )
    columns.extend(
        [
            sa.Column(
                "status", sa.String(length=20), nullable=False, server_default=status_default
            ),
            sa.Column("client_channel", sa.String(length=20), nullable=False),
            sa.Column("client_external_id", sa.String(length=255), nullable=False),
            sa.Column("client_name", sa.String(length=255), nullable=False),
            sa.Column("client_contact", sa.String(length=255), nullable=True),
            sa.Column("comment", sa.Text(), nullable=True),
            sa.Column("amount", sa.Integer(), nullable=True),
            sa.Column("payment_deadline", sa.DateTime(timezone=True), nullable=True),
            sa.Column("paid_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("receipt_attempts", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("receipt_file_unique_id", sa.String(length=255), nullable=True),
            sa.Column("receipt_check", sa.JSON(), nullable=True),
        ]
    )
    if with_admin_reminder:
        columns.append(sa.Column("admin_reminded_at", sa.DateTime(timezone=True), nullable=True))
    columns.extend(
        [
            sa.Column("client_reminded_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column(
                "created_at",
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
        ]
    )
    return sa.Table(
        APPOINTMENTS_TABLE,
        sa.MetaData(),
        *columns,
        sa.Index("ix_booking_appointments_assistant_id", "assistant_id"),
        sa.Index("ix_booking_appointments_slot_id", "slot_id"),
        sa.Index("ix_booking_appointments_status", "status"),
        sa.Index("ix_booking_appointments_client_external_id", "client_external_id"),
        sa.Index(RECEIPT_INDEX, "receipt_file_unique_id"),
    )


def upgrade() -> None:
    op.drop_column("booking_settings", "pending_reminder_minutes")
    op.add_column(
        "booking_settings",
        sa.Column("prepayment_enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column(
        "booking_settings",
        sa.Column("prepayment_amount", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column(
        "booking_settings",
        sa.Column("payment_details", sa.Text(), nullable=False, server_default=""),
    )
    op.add_column(
        "booking_settings",
        sa.Column("payment_recipient", sa.String(length=200), nullable=False, server_default=""),
    )
    op.add_column(
        "booking_settings",
        sa.Column("payment_hold_minutes", sa.Integer(), nullable=False, server_default="30"),
    )
    op.add_column(
        "booking_settings",
        sa.Column("receipt_max_attempts", sa.Integer(), nullable=False, server_default="3"),
    )

    op.add_column("booking_appointments", sa.Column("amount", sa.Integer(), nullable=True))
    op.add_column(
        "booking_appointments",
        sa.Column("payment_deadline", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "booking_appointments", sa.Column("paid_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column(
        "booking_appointments",
        sa.Column("receipt_attempts", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column(
        "booking_appointments",
        sa.Column("receipt_file_unique_id", sa.String(length=255), nullable=True),
    )
    op.add_column("booking_appointments", sa.Column("receipt_check", sa.JSON(), nullable=True))
    op.create_index(RECEIPT_INDEX, "booking_appointments", ["receipt_file_unique_id"])

    # Слот, который держал запрос переноса, снова свободен: перенос схлопнулся.
    op.execute(
        "UPDATE booking_slots SET status = 'free' WHERE id IN "
        "(SELECT pending_slot_id FROM booking_appointments WHERE pending_slot_id IS NOT NULL)"
    )
    # Ожидание решения стало занятостью боевой записи.
    op.execute("UPDATE booking_slots SET status = 'busy' WHERE status = 'pending'")
    op.execute(
        "UPDATE booking_appointments SET status = 'booked' "
        "WHERE status IN ('pending', 'confirmed', 'reschedule_pending')"
    )
    op.execute("UPDATE booking_appointments SET status = 'cancelled' WHERE status = 'declined'")
    op.execute("UPDATE booking_appointment_events SET kind = 'paid' WHERE kind = 'confirmed'")
    op.execute("UPDATE booking_appointment_events SET kind = 'cancelled' WHERE kind = 'declined'")
    op.execute(
        "UPDATE booking_appointment_events SET kind = 'rescheduled' "
        "WHERE kind IN ('reschedule_requested', 'reschedule_confirmed', 'reschedule_declined')"
    )
    op.execute("DELETE FROM booking_appointment_events WHERE kind = 'reminder_admin'")

    # SQLite не умеет DROP COLUMN для колонки из внешнего ключа: таблица пересоздаётся.
    with op.batch_alter_table(
        APPOINTMENTS_TABLE,
        copy_from=appointments_table(
            with_pending_slot=True, with_admin_reminder=True, status_default="pending"
        ),
    ) as batch:
        batch.drop_column("pending_slot_id")
        # Отметка напоминания администратору: напоминать о заявке больше некому.
        batch.drop_column("admin_reminded_at")
        batch.alter_column("status", server_default="booked")


def downgrade() -> None:
    # Обратный маппинг данных: боевые записи снова ждут решения администратора.
    op.execute("UPDATE booking_slots SET status = 'pending' WHERE status = 'held'")
    op.execute("UPDATE booking_appointments SET status = 'confirmed' WHERE status = 'booked'")
    op.execute(
        "UPDATE booking_appointments SET status = 'pending' WHERE status = 'awaiting_payment'"
    )
    op.execute("UPDATE booking_appointments SET status = 'cancelled' WHERE status = 'expired'")
    op.execute("UPDATE booking_appointment_events SET kind = 'confirmed' WHERE kind = 'paid'")
    op.execute(
        "UPDATE booking_appointment_events SET kind = 'reschedule_requested' "
        "WHERE kind = 'rescheduled'"
    )
    op.execute(
        "DELETE FROM booking_appointment_events "
        "WHERE kind IN ('receipt_received', 'receipt_rejected', 'expired')"
    )

    with op.batch_alter_table(
        APPOINTMENTS_TABLE,
        copy_from=appointments_table(
            with_pending_slot=False, with_admin_reminder=False, status_default="booked"
        ),
    ) as batch:
        batch.drop_index(RECEIPT_INDEX)
        batch.drop_column("receipt_check")
        batch.drop_column("receipt_file_unique_id")
        batch.drop_column("receipt_attempts")
        batch.drop_column("paid_at")
        batch.drop_column("payment_deadline")
        batch.drop_column("amount")
        # Ссылка на слот переноса возвращается без FK: у схлопнутых переносов
        # ссылаться уже не на что.
        batch.add_column(sa.Column("pending_slot_id", sa.Uuid(), nullable=True))
        batch.add_column(sa.Column("admin_reminded_at", sa.DateTime(timezone=True), nullable=True))
        batch.alter_column("status", server_default="pending")

    op.drop_column("booking_settings", "receipt_max_attempts")
    op.drop_column("booking_settings", "payment_hold_minutes")
    op.drop_column("booking_settings", "payment_recipient")
    op.drop_column("booking_settings", "payment_details")
    op.drop_column("booking_settings", "prepayment_amount")
    op.drop_column("booking_settings", "prepayment_enabled")
    op.add_column(
        "booking_settings",
        sa.Column("pending_reminder_minutes", sa.Integer(), nullable=False, server_default="30"),
    )
