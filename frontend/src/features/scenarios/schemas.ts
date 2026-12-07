import { z } from 'zod'

export const scenarioNameSchema = z.object({
  name: z
    .string()
    .trim()
    .min(2, 'Название должно содержать минимум 2 символа')
    .max(255, 'Название слишком длинное'),
})

export type ScenarioNameValues = z.infer<typeof scenarioNameSchema>
