import { z } from 'zod'

import { parseRublesToMinor } from '@/shared/lib/money'

/** Ограничение бэкенда: 100 000 000 копеек. */
export const MAX_MONEY_MINOR = 100_000_000

export const billingPriceSchema = z.object({
  price: z
    .string()
    .trim()
    .min(1, 'Укажите стоимость запроса')
    .refine((value) => {
      const minor = parseRublesToMinor(value)
      return minor !== null && minor <= MAX_MONEY_MINOR
    }, 'Введите сумму в рублях с копейками, не больше 1 000 000'),
})

export type BillingPriceValues = z.infer<typeof billingPriceSchema>

export const topUpSchema = z.object({
  amount: z
    .string()
    .trim()
    .min(1, 'Укажите сумму пополнения')
    .refine((value) => {
      const minor = parseRublesToMinor(value)
      return minor !== null && minor >= 1 && minor <= MAX_MONEY_MINOR
    }, 'Введите сумму в рублях с копейками, не больше 1 000 000'),
  promoCode: z.string().trim().max(64, 'Промокод слишком длинный'),
  comment: z.string().trim().max(255, 'Комментарий слишком длинный'),
})

export type TopUpValues = z.infer<typeof topUpSchema>

export const promoCodeCreateSchema = z
  .object({
    code: z
      .string()
      .trim()
      .min(2, 'Код должен содержать минимум 2 символа')
      .max(64, 'Код слишком длинный'),
    kind: z.enum(['bonus', 'discount']),
    percent: z
      .string()
      .trim()
      .min(1, 'Укажите процент')
      .refine((value) => {
        const percent = Number(value)
        return Number.isInteger(percent) && percent >= 1 && percent <= 100
      }, 'Целое число от 1 до 100'),
    discountDays: z.string().trim(),
    expiresAt: z.string().trim(),
    maxRedemptions: z.string().trim(),
    isActive: z.boolean(),
  })
  .superRefine((values, ctx) => {
    if (values.expiresAt && !/^\d{4}-\d{2}-\d{2}$/.test(values.expiresAt)) {
      ctx.addIssue({
        code: 'custom',
        path: ['expiresAt'],
        message: 'Укажите корректную дату',
      })
    }

    if (values.maxRedemptions) {
      const limit = Number(values.maxRedemptions)
      if (!Number.isInteger(limit) || limit < 1) {
        ctx.addIssue({
          code: 'custom',
          path: ['maxRedemptions'],
          message: 'Укажите целое число не меньше 1 или оставьте поле пустым',
        })
      }
    }

    if (values.kind !== 'discount' || !values.discountDays) {
      return
    }

    const days = Number(values.discountDays)
    if (!Number.isInteger(days) || days < 1 || days > 3650) {
      ctx.addIssue({
        code: 'custom',
        path: ['discountDays'],
        message: 'Укажите целое число дней: от 1 до 3650 или оставьте поле пустым',
      })
    }
  })

export type PromoCodeCreateValues = z.infer<typeof promoCodeCreateSchema>
