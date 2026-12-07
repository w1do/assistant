"""Схемы баланса, транзакций, цены запроса и промокодов."""

from datetime import datetime
from uuid import UUID

from pydantic import Field, field_validator, model_validator

from app.shared.enums import BalanceTransactionKind, PromoCodeKind
from app.shared.schemas import APIModel


class BillingDiscountRead(APIModel):
    """Действующая скидка на стоимость запроса."""

    code: str
    percent: int
    until: datetime | None = None


class WorkspaceBillingRead(APIModel):
    workspace_id: UUID
    balance_minor: int
    request_price_minor: int
    price_minor: int
    discount: BillingDiscountRead | None = None


class BalanceTransactionRead(APIModel):
    id: UUID
    kind: BalanceTransactionKind
    amount_minor: int
    balance_after_minor: int
    base_price_minor: int | None = None
    price_minor: int | None = None
    comment: str | None = None
    created_at: datetime


class PromoActivationRequest(APIModel):
    code: str = Field(min_length=1, max_length=64)

    @field_validator("code")
    @classmethod
    def _strip_code(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Промокод не может быть пустым")
        return value


class BillingSettingsRead(APIModel):
    request_price_minor: int
    updated_at: datetime | None = None


class BillingSettingsUpdate(APIModel):
    request_price_minor: int = Field(ge=0, le=100_000_000)


class AdminAccountRead(APIModel):
    workspace_id: UUID
    name: str
    slug: str
    owner_email: str
    balance_minor: int
    created_at: datetime


class BalanceTopUpRequest(APIModel):
    amount_minor: int = Field(ge=1, le=100_000_000)
    promo_code: str | None = Field(default=None, max_length=64)
    comment: str | None = Field(default=None, max_length=255)

    @field_validator("promo_code")
    @classmethod
    def _blank_to_none(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        return value or None


class BalanceTopUpRead(APIModel):
    workspace_id: UUID
    balance_minor: int
    credited_minor: int
    bonus_minor: int
    promo_code: str | None = None


class PromoCodeCreate(APIModel):
    code: str = Field(min_length=2, max_length=64)
    kind: PromoCodeKind
    percent: int = Field(ge=1, le=100)
    discount_days: int | None = Field(default=None, ge=1, le=3650)
    expires_at: datetime | None = None
    max_redemptions: int | None = Field(default=None, ge=1, le=1_000_000)
    is_active: bool = True

    @field_validator("code")
    @classmethod
    def _normalize_code(cls, value: str) -> str:
        return normalize_promo_code(value)


class PromoCodeUpdate(APIModel):
    """Частичное обновление: null допустим только у необязательных полей.

    Явный null у `code`, `kind`, `percent` и `is_active` — ошибка валидации (422),
    а не падение на NOT NULL в базе.
    """

    code: str | None = Field(default=None, min_length=2, max_length=64)
    kind: PromoCodeKind | None = None
    percent: int | None = Field(default=None, ge=1, le=100)
    discount_days: int | None = Field(default=None, ge=1, le=3650)
    expires_at: datetime | None = None
    max_redemptions: int | None = Field(default=None, ge=1, le=1_000_000)
    is_active: bool | None = None

    @field_validator("code")
    @classmethod
    def _normalize_code(cls, value: str | None) -> str | None:
        return normalize_promo_code(value) if value is not None else None

    @model_validator(mode="after")
    def _required_fields_cannot_be_null(self) -> "PromoCodeUpdate":
        optional = {"discount_days", "expires_at", "max_redemptions"}
        for field in self.model_fields_set - optional:
            if getattr(self, field) is None:
                raise ValueError(f"Поле {field} не может быть null")
        return self


class PromoCodeRead(APIModel):
    id: UUID
    code: str
    kind: PromoCodeKind
    percent: int
    discount_days: int | None = None
    expires_at: datetime | None = None
    max_redemptions: int | None = None
    redemptions_count: int = 0
    is_active: bool
    created_at: datetime


def normalize_promo_code(value: str) -> str:
    """Промокоды хранятся и сравниваются в верхнем регистре без краёв."""
    code = value.strip().upper()
    if not code:
        raise ValueError("Промокод не может быть пустым")
    return code
