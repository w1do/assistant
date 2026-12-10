"""Заявки без подтверждения: статусы только `new` и `done`.

Что меняется:

* `leads.status` — набор значений сужен до `new` (ждёт обработки) и `done`
  (обработана); заявка больше не подтверждается и не отклоняется;
* прежние решения сводятся к `done`: `confirmed` и `declined` описывали одну и ту
  же реальность — администратор уже посмотрел заявку;
* `downgrade` возвращает `done` в `confirmed`, чтобы откат был безопасным.

Тип столбца остаётся `VARCHAR(20)` (`native_enum=False`, как в `0010_leads`):
нативный enum в базе ядро не заводит.

Revision ID: 0012_leads_without_confirmation
Revises: 0011_assistant_guard_policy
Create Date: 2026-12-09 00:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0012_leads_without_confirmation"
down_revision: str | None = "0011_assistant_guard_policy"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

lead_status = sa.Enum("new", "done", name="lead_status", native_enum=False, length=20)
legacy_lead_status = sa.Enum(
    "new",
    "confirmed",
    "declined",
    name="lead_status",
    native_enum=False,
    length=20,
)

DECIDED_TO_DONE = sa.text(
    "UPDATE leads SET status = 'done' WHERE status IN ('confirmed', 'declined')"
)
DONE_TO_CONFIRMED = sa.text("UPDATE leads SET status = 'confirmed' WHERE status = 'done'")


def upgrade() -> None:
    op.execute(DECIDED_TO_DONE)
    with op.batch_alter_table("leads") as batch:
        batch.alter_column(
            "status",
            type_=lead_status,
            existing_type=legacy_lead_status,
            existing_nullable=False,
            existing_server_default="new",
        )


def downgrade() -> None:
    op.execute(DONE_TO_CONFIRMED)
    with op.batch_alter_table("leads") as batch:
        batch.alter_column(
            "status",
            type_=legacy_lead_status,
            existing_type=lead_status,
            existing_nullable=False,
            existing_server_default="new",
        )
