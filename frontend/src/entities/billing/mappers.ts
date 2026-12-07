import type {
  AdminAccount,
  BalanceTopUpResult,
  BalanceTransactionKind,
  BillingSettings,
  BillingTransaction,
  PromoCode,
  PromoCodeKind,
  WorkspaceBilling,
} from './types'

export interface BillingDiscountDto {
  code: string
  percent: number
  until: string | null
}

export interface WorkspaceBillingDto {
  workspace_id: string
  balance_minor: number
  request_price_minor: number
  price_minor: number
  discount: BillingDiscountDto | null
}

export interface BillingTransactionDto {
  id: string
  kind: string
  amount_minor: number
  balance_after_minor: number
  base_price_minor: number | null
  price_minor: number | null
  comment: string | null
  created_at: string
}

export interface BillingSettingsDto {
  request_price_minor: number
  updated_at: string | null
}

export interface AdminAccountDto {
  workspace_id: string
  name: string
  slug: string
  owner_email: string
  balance_minor: number
  created_at: string
}

export interface BalanceTopUpDto {
  workspace_id: string
  balance_minor: number
  credited_minor: number
  bonus_minor: number
  promo_code: string | null
}

export interface PromoCodeDto {
  id: string
  code: string
  kind: string
  percent: number
  discount_days: number | null
  expires_at: string | null
  max_redemptions: number | null
  redemptions_count: number
  is_active: boolean
  created_at: string
}

const TRANSACTION_KINDS: readonly BalanceTransactionKind[] = ['topup', 'bonus', 'charge']
const PROMO_KINDS: readonly PromoCodeKind[] = ['bonus', 'discount']

export function mapTransactionKind(value: string): BalanceTransactionKind {
  return TRANSACTION_KINDS.includes(value as BalanceTransactionKind)
    ? (value as BalanceTransactionKind)
    : 'other'
}

export function mapPromoCodeKind(value: string): PromoCodeKind {
  return PROMO_KINDS.includes(value as PromoCodeKind) ? (value as PromoCodeKind) : 'bonus'
}

export function mapWorkspaceBilling(dto: WorkspaceBillingDto): WorkspaceBilling {
  return {
    workspaceId: dto.workspace_id,
    balanceMinor: dto.balance_minor,
    requestPriceMinor: dto.request_price_minor,
    priceMinor: dto.price_minor,
    discount: dto.discount
      ? {
          code: dto.discount.code,
          percent: dto.discount.percent,
          until: dto.discount.until,
        }
      : null,
  }
}

export function mapBillingTransaction(dto: BillingTransactionDto): BillingTransaction {
  return {
    id: dto.id,
    kind: mapTransactionKind(dto.kind),
    amountMinor: dto.amount_minor,
    balanceAfterMinor: dto.balance_after_minor,
    basePriceMinor: dto.base_price_minor,
    priceMinor: dto.price_minor,
    comment: dto.comment,
    createdAt: dto.created_at,
  }
}

export function mapBillingSettings(dto: BillingSettingsDto): BillingSettings {
  return {
    requestPriceMinor: dto.request_price_minor,
    updatedAt: dto.updated_at,
  }
}

export function mapAdminAccount(dto: AdminAccountDto): AdminAccount {
  return {
    workspaceId: dto.workspace_id,
    name: dto.name,
    slug: dto.slug,
    ownerEmail: dto.owner_email,
    balanceMinor: dto.balance_minor,
    createdAt: dto.created_at,
  }
}

export function mapBalanceTopUp(dto: BalanceTopUpDto): BalanceTopUpResult {
  return {
    workspaceId: dto.workspace_id,
    balanceMinor: dto.balance_minor,
    creditedMinor: dto.credited_minor,
    bonusMinor: dto.bonus_minor,
    promoCode: dto.promo_code,
  }
}

export function mapPromoCode(dto: PromoCodeDto): PromoCode {
  return {
    id: dto.id,
    code: dto.code,
    kind: mapPromoCodeKind(dto.kind),
    percent: dto.percent,
    discountDays: dto.discount_days,
    expiresAt: dto.expires_at,
    maxRedemptions: dto.max_redemptions,
    redemptionsCount: dto.redemptions_count,
    isActive: Boolean(dto.is_active),
    createdAt: dto.created_at,
  }
}
