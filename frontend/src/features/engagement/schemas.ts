import { z } from 'zod'

export const BROADCAST_MAX_LENGTH = 4096
export const MAX_MANUAL_TAGS = 20
export const MAX_TAG_LENGTH = 32

export const broadcastSchema = z.object({
  tag: z.string().trim().max(64).nullable(),
  text: z
    .string()
    .trim()
    .min(1, 'Введите текст рассылки')
    .max(BROADCAST_MAX_LENGTH, `Максимум ${BROADCAST_MAX_LENGTH} символов`),
})

export type BroadcastValues = z.infer<typeof broadcastSchema>

export const manualTagsSchema = z.object({
  tags: z
    .array(z.string().trim().min(1, 'Тег не может быть пустым').max(MAX_TAG_LENGTH))
    .max(MAX_MANUAL_TAGS, `Можно указать не больше ${MAX_MANUAL_TAGS} тегов`),
})

export type ManualTagsValues = z.infer<typeof manualTagsSchema>

export function normalizeManualTags(values: string[]): string[] {
  const result: string[] = []

  for (const value of values) {
    for (const part of value.split(',')) {
      const tag = part.trim().toLowerCase().slice(0, MAX_TAG_LENGTH)
      if (tag && !result.includes(tag)) {
        result.push(tag)
      }
    }
  }

  return result.slice(0, MAX_MANUAL_TAGS)
}
