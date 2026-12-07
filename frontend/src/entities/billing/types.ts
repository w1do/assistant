export interface BillingDiscount {
  code: string
  percent: number
  until: string | null
}

export interface WorkspaceBilling {
  workspaceId: string
  balanceMinor: number
  requestPriceMinor: number
  priceMinor: number
  discount: BillingDiscount | null
}

export type BalanceTransactionKind = 'topup' | 'bonus' | 'charge' | 'other'

export interface BillingTransaction {
  id: string
  kind: BalanceTransactionKind
  amountMinor: number
  balanceAfterMinor: number
  basePriceMinor: number | null
  priceMinor: number | null
  comment: string | null
  createdAt: string
}

export interface BillingSettings {
  requestPriceMinor: number
  updatedAt: string | null
}

export interface AdminAccount {
  workspaceId: string
  name: string
  slug: string
  ownerEmail: string
  balanceMinor: number
  createdAt: string
}

export interface BalanceTopUpResult {
  workspaceId: string
  balanceMinor: number
  creditedMinor: number
  bonusMinor: number
  promoCode: string | null
}

export type PromoCodeKind = 'bonus' | 'discount'

export interface PromoCode {
  id: string
  code: string
  kind: PromoCodeKind
  percent: number
  discountDays: number | null
  expiresAt: string | null
  maxRedemptions: number | null
  redemptionsCount: number
  isActive: boolean
  createdAt: string
}

export const balanceTransactionKindLabels: Record<BalanceTransactionKind, string> = {
  topup: 'Пополнение',
  bonus: 'Бонус',
  charge: 'Списание',
  other: 'Другое',
}

export const promoCodeKindLabels: Record<PromoCodeKind, string> = {
  bonus: 'Бонус к пополнению',
  discount: 'Скидка на запросы',
}
