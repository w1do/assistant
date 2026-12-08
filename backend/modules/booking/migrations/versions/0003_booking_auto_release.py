"""Модуль «Записи»: автоосвобождение слота по окончании его времени.

Настройка `auto_release_enabled` (по умолчанию включена) снимает занятость с
завершившихся слотов: слот снова свободен, а подтверждённая заявка получает статус
`completed`. Ждующие решения заявки (`pending`, `reschedule_pending`) не истекают, а
закрытые вручную слоты не освобождаются никогда.

Revision ID: 0003_booking_auto_release
Revises: 0002_booking_dialogs
Create Date: 2026-12-08 00:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003_booking_auto_release"
down_revision: str | None = "0002_booking_dialogs"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "booking_settings",
        sa.Column(
            "auto_release_enabled",
            sa.Boolean(),
            nullable=False,
            server_default=sa.true(),
        ),
    )


def downgrade() -> None:
    op.drop_column("booking_settings", "auto_release_enabled")
