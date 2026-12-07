"""Единый баланс аккаунта, транзакции, промокоды и цена запроса."""

import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    Enum,
    ForeignKey,
    Integer,
    String,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.shared.enums import BalanceTransactionKind, PromoCodeKind, enum_values
from app.shared.models import TimestampMixin, UTCDateTime
from app.shared.time import utcnow

DEFAULT_REQUEST_PRICE_MINOR = 10

promo_code_kind_type = Enum(
    PromoCodeKind,
    name="promo_code_kind",
    native_enum=False,
    length=20,
    values_callable=enum_values,
)
balance_kind_type = Enum(
    BalanceTransactionKind,
    name="balance_transaction_kind",
    native_enum=False,
    length=20,
    values_callable=enum_values,
)


class BillingSetting(Base):
    """Единственная строка настроек биллинга платформы: цена запроса в копейках."""

    __tablename__ = "billing_settings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    request_price_minor: Mapped[int] = mapped_column(
        Integer, nullable=False, default=DEFAULT_REQUEST_PRICE_MINOR
    )
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), default=utcnow, onupdate=utcnow, nullable=False
    )


class PromoCode(TimestampMixin, Base):
    """Промокод: бонус к пополнению или скидка на стоимость запроса."""

    __tablename__ = "promo_codes"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    code: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    kind: Mapped[PromoCodeKind] = mapped_column(promo_code_kind_type, nullable=False)
    percent: Mapped[int] = mapped_column(Integer, nullable=False)
    # Период действия скидки в днях от активации; NULL — бессрочно.
    discount_days: Mapped[int | None] = mapped_column(Integer, nullable=True)
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default="true"
    )
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )


class BalanceTransaction(Base):
    """Движение по балансу: пополнение, бонус по промокоду и списание за ответ."""

    __tablename__ = "balance_transactions"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True
    )
    kind: Mapped[BalanceTransactionKind] = mapped_column(balance_kind_type, nullable=False)
    amount_minor: Mapped[int] = mapped_column(Integer, nullable=False)
    balance_after_minor: Mapped[int] = mapped_column(Integer, nullable=False)
    base_price_minor: Mapped[int | None] = mapped_column(Integer, nullable=True)
    price_minor: Mapped[int | None] = mapped_column(Integer, nullable=True)
    promo_code_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("promo_codes.id", ondelete="SET NULL"), nullable=True
    )
    request_log_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("request_logs.id", ondelete="SET NULL"), nullable=True
    )
    comment: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, nullable=False)
