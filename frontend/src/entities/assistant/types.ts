export type AssistantTone = 'friendly' | 'formal' | 'neutral' | 'playful'
export type AssistantLanguage = 'ru' | 'en' | 'auto'
export type WebhookStatus = 'none' | 'ok' | 'error'

export interface Assistant {
  id: string
  workspaceId: string
  name: string
  avatarUrl: string | null
  telegramBotId: number | null
  botTokenMasked: string | null
  botUsername: string | null
  adminIds: number[]
  systemPrompt: string
  tone: AssistantTone
  language: AssistantLanguage
  isActive: boolean
  webhookStatus: WebhookStatus
  webhookError: string | null
  reactivationEnabled: boolean
  reactivationDays: number | null
  reactivationText: string | null
  apiEnabled: boolean
  documentsCount: number | null
  createdAt: string
  updatedAt: string
}

export interface AssistantCreateInput {
  name: string
  botToken?: string
  adminIds?: number[]
  systemPrompt?: string
  tone?: AssistantTone
  language?: AssistantLanguage
}

export interface AssistantUpdateInput {
  name?: string
  botToken?: string
  adminIds?: number[]
  systemPrompt?: string
  tone?: AssistantTone
  language?: AssistantLanguage
  reactivationEnabled?: boolean
  reactivationDays?: number
  reactivationText?: string
  apiEnabled?: boolean
}

export const assistantToneLabels: Record<AssistantTone, string> = {
  friendly: 'Дружелюбный',
  formal: 'Официальный',
  neutral: 'Нейтральный',
  playful: 'Игривый',
}

export const assistantLanguageLabels: Record<AssistantLanguage, string> = {
  ru: 'Русский',
  en: 'English',
  auto: 'Определять автоматически',
}

export const webhookStatusLabels: Record<WebhookStatus, string> = {
  none: 'Webhook не настроен',
  ok: 'Webhook активен',
  error: 'Ошибка webhook',
}
