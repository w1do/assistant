import { describe, expect, it } from 'vitest'

import { mapPromoCode, mapTransactionKind } from './mappers'

describe('mapTransactionKind', () => {
  it('неизвестный вид операции не превращает в пополнение', () => {
    expect(mapTransactionKind('refund')).toBe('other')
  })

  it('сохраняет известные виды операций', () => {
    expect(mapTransactionKind('charge')).toBe('charge')
  })
})

describe('mapPromoCode', () => {
  it('переносит срок, лимит и число погашений', () => {
    expect(
      mapPromoCode({
        id: 'p-1',
        code: 'SALE2026',
        kind: 'discount',
        percent: 20,
        discount_days: 14,
        expires_at: '2026-12-31T23:59:59Z',
        max_redemptions: 10,
        redemptions_count: 3,
        is_active: true,
        created_at: '2026-03-01T10:00:00Z',
      }),
    ).toMatchObject({
      expiresAt: '2026-12-31T23:59:59Z',
      maxRedemptions: 10,
      redemptionsCount: 3,
    })
  })
})
