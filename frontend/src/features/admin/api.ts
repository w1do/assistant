import {
  mapAdminAccount,
  mapBalanceTopUp,
  mapBillingSettings,
  mapPromoCode,
  type AdminAccountDto,
  type BalanceTopUpDto,
  type BillingSettingsDto,
  type PromoCodeDto,
} from '@/entities/billing'
import type {
  AdminAccount,
  BalanceTopUpResult,
  BillingSettings,
  PromoCode,
  PromoCodeKind,
} from '@/entities/billing'
import { endpoints } from '@/shared/api/endpoints'
import { request } from '@/shared/api/http-client'

export interface PromoCodePayload {
  code: string
  kind: PromoCodeKind
  percent: number
  discountDays: number | null
  expiresAt: string | null
  maxRedemptions: number | null
  isActive: boolean
}

export interface BalanceTopUpPayload {
  amountMinor: number
  promoCode: string | null
  comment: string | null
  idempotencyKey: string
}

export async function fetchBillingSettings(): Promise<BillingSettings> {
  const data = await request<BillingSettingsDto>(endpoints.admin.billingSettings)
  return mapBillingSettings(data)
}

export async function updateRequestPrice(requestPriceMinor: number): Promise<BillingSettings> {
  const data = await request<BillingSettingsDto>(endpoints.admin.billingSettings, {
    method: 'PUT',
    body: { request_price_minor: requestPriceMinor },
  })

  return mapBillingSettings(data)
}

export async function listAdminAccounts(
  search: string,
  page: number,
  pageSize: number,
): Promise<AdminAccount[]> {
  const query = new URLSearchParams({ page: String(page), page_size: String(pageSize) })
  const term = search.trim()
  if (term) {
    query.set('search', term)
  }

  const data = await request<AdminAccountDto[]>(
    `${endpoints.admin.accounts}?${query.toString()}`,
  )

  return data.map(mapAdminAccount)
}

export async function topUpBalance(
  workspaceId: string,
  payload: BalanceTopUpPayload,
): Promise<BalanceTopUpResult> {
  const data = await request<BalanceTopUpDto>(endpoints.admin.accountBalance(workspaceId), {
    method: 'POST',
    headers: { 'Idempotency-Key': payload.idempotencyKey },
    body: {
      amount_minor: payload.amountMinor,
      promo_code: payload.promoCode,
      comment: payload.comment,
    },
  })

  return mapBalanceTopUp(data)
}

export async function listPromoCodes(): Promise<PromoCode[]> {
  const data = await request<PromoCodeDto[]>(endpoints.admin.promoCodes)
  return data.map(mapPromoCode)
}

function promoCodeBody(payload: PromoCodePayload) {
  return {
    code: payload.code,
    kind: payload.kind,
    percent: payload.percent,
    discount_days: payload.kind === 'discount' ? payload.discountDays : null,
    expires_at: payload.expiresAt,
    max_redemptions: payload.maxRedemptions,
    is_active: payload.isActive,
  }
}

export async function createPromoCode(payload: PromoCodePayload): Promise<PromoCode> {
  const data = await request<PromoCodeDto>(endpoints.admin.promoCodes, {
    method: 'POST',
    body: promoCodeBody(payload),
  })

  return mapPromoCode(data)
}

export async function updatePromoCode(
  promoId: string,
  payload: PromoCodePayload,
): Promise<PromoCode> {
  const data = await request<PromoCodeDto>(endpoints.admin.promoCode(promoId), {
    method: 'PATCH',
    body: promoCodeBody(payload),
  })

  return mapPromoCode(data)
}

export async function deletePromoCode(promoId: string): Promise<void> {
  await request<void>(endpoints.admin.promoCode(promoId), { method: 'DELETE' })
}
