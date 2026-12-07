import { z } from 'zod'

export const promoCodeSchema = z.object({
  code: z
    .string()
    .trim()
    .min(1, 'Введите промокод')
    .max(64, 'Промокод слишком длинный'),
})

export type PromoCodeValues = z.infer<typeof promoCodeSchema>
