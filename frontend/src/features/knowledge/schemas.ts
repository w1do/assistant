import { z } from 'zod'

export const EXTERNAL_KNOWLEDGE_URL_MAX_LENGTH = 512
export const EXTERNAL_KNOWLEDGE_PROJECT_MAX_LENGTH = 128
export const EXTERNAL_KNOWLEDGE_API_KEY_MAX_LENGTH = 512

const externalKnowledgeUrlSchema = z
  .string()
  .trim()
  .max(
    EXTERNAL_KNOWLEDGE_URL_MAX_LENGTH,
    `Ссылка API слишком длинная (максимум ${EXTERNAL_KNOWLEDGE_URL_MAX_LENGTH} символов)`,
  )
  .refine((value) => {
    if (value === '') return true
    try {
      const url = new URL(value)
      return url.protocol === 'http:' || url.protocol === 'https:'
    } catch {
      return false
    }
  }, 'Укажите ссылку вида https://rag.w1do.ru/api/v1')

const externalKnowledgeFieldsSchema = z.object({
  enabled: z.boolean(),
  url: externalKnowledgeUrlSchema,
  projectId: z
    .string()
    .trim()
    .max(
      EXTERNAL_KNOWLEDGE_PROJECT_MAX_LENGTH,
      `Идентификатор проекта слишком длинный (максимум ${EXTERNAL_KNOWLEDGE_PROJECT_MAX_LENGTH} символов)`,
    ),
  apiKey: z
    .string()
    .trim()
    .max(
      EXTERNAL_KNOWLEDGE_API_KEY_MAX_LENGTH,
      `API-ключ слишком длинный (максимум ${EXTERNAL_KNOWLEDGE_API_KEY_MAX_LENGTH} символов)`,
    ),
  clearApiKey: z.boolean(),
})

export type ExternalKnowledgeValues = z.infer<typeof externalKnowledgeFieldsSchema>

/** Схема настроек: при включённой базе нужны адрес, проект и ключ (новый или сохранённый). */
export function createExternalKnowledgeSchema(hasSavedKey: boolean) {
  return externalKnowledgeFieldsSchema.superRefine((values, ctx) => {
    if (!values.enabled) return

    if (!values.url) {
      ctx.addIssue({
        code: 'custom',
        path: ['url'],
        message: 'Укажите ссылку API',
      })
    }

    if (!values.projectId) {
      ctx.addIssue({
        code: 'custom',
        path: ['projectId'],
        message: 'Укажите проект (project_id)',
      })
    }

    if (values.apiKey) return

    if (values.clearApiKey) {
      ctx.addIssue({
        code: 'custom',
        path: ['clearApiKey'],
        message:
          'Нельзя очистить ключ при включённой внешней базе знаний — введите новый ключ или выключите базу',
      })
      return
    }

    if (!hasSavedKey) {
      ctx.addIssue({
        code: 'custom',
        path: ['apiKey'],
        message: 'Введите API-ключ',
      })
    }
  })
}
