import { z } from 'zod'

export const createWorkspaceSchema = z.object({
  name: z
    .string()
    .trim()
    .min(2, 'Название должно содержать минимум 2 символа')
    .max(80, 'Название слишком длинное'),
})

export type CreateWorkspaceValues = z.infer<typeof createWorkspaceSchema>

const httpUrl = z.url({ protocol: /^https?$/ })

const llmUrlField = z
  .string()
  .trim()
  .max(500, 'URL слишком длинный')
  .refine(
    (value) => value === '' || httpUrl.safeParse(value).success,
    'URL должен начинаться с http:// или https://',
  )

const llmModelField = z.string().trim().max(200, 'Название модели слишком длинное')

const llmKeyField = z.string().trim().max(500, 'Ключ слишком длинный')

export const workspaceSettingsSchema = z.object({
  name: z
    .string()
    .trim()
    .min(2, 'Название должно содержать минимум 2 символа')
    .max(80, 'Название слишком длинное'),
  llmApiKey: z.string().trim().max(500, 'Ключ слишком длинный').optional().or(z.literal('')),
  llmChatBaseUrl: llmUrlField,
  llmChatModel: llmModelField,
  llmChatApiKey: llmKeyField,
  llmEmbeddingProvider: z.enum(['openai', 'ollama']),
  llmEmbeddingBaseUrl: llmUrlField,
  llmEmbeddingModel: llmModelField,
  llmEmbeddingApiKey: llmKeyField,
})

export type WorkspaceSettingsValues = z.infer<typeof workspaceSettingsSchema>

export const inviteSchema = z.object({
  email: z.email('Некорректный email'),
  role: z.enum(['admin', 'editor'], 'Выберите роль'),
})

export type InviteValues = z.infer<typeof inviteSchema>
