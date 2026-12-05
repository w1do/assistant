import { z } from 'zod'

export const createWorkspaceSchema = z.object({
  name: z
    .string()
    .trim()
    .min(2, 'Название должно содержать минимум 2 символа')
    .max(80, 'Название слишком длинное'),
})

export type CreateWorkspaceValues = z.infer<typeof createWorkspaceSchema>

export const workspaceSettingsSchema = z.object({
  name: z
    .string()
    .trim()
    .min(2, 'Название должно содержать минимум 2 символа')
    .max(80, 'Название слишком длинное'),
  llmApiKey: z.string().trim().max(200, 'Ключ слишком длинный').optional().or(z.literal('')),
})

export type WorkspaceSettingsValues = z.infer<typeof workspaceSettingsSchema>

export const inviteSchema = z.object({
  email: z.email('Некорректный email'),
  role: z.enum(['admin', 'editor'], 'Выберите роль'),
})

export type InviteValues = z.infer<typeof inviteSchema>
