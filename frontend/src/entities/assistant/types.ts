export type AssistantTone = 'friendly' | 'formal' | 'neutral' | 'playful'
export type AssistantLanguage = 'ru' | 'en' | 'auto'
export type WebhookStatus = 'none' | 'ok' | 'error'
export type GuardEventKind = 'in' | 'out'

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
  strictMode: boolean
  topicScope: string | null
  blockedTopics: string[]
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

/** Срабатывание гарда: проверка запроса пользователя («in») или ответа модели («out»). */
export interface GuardEvent {
  id: string
  kind: GuardEventKind
  reason: string
  snippet: string
  createdAt: string
}

export interface AssistantCreateInput {
  name: string
  botToken?: string
  adminIds?: number[]
  systemPrompt?: string
  tone?: AssistantTone
  language?: AssistantLanguage
  strictMode?: boolean
  topicScope?: string | null
  blockedTopics?: string[]
}

export interface AssistantUpdateInput {
  name?: string
  botToken?: string
  adminIds?: number[]
  systemPrompt?: string
  tone?: AssistantTone
  language?: AssistantLanguage
  strictMode?: boolean
  topicScope?: string | null
  blockedTopics?: string[]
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

export const guardEventKindLabels: Record<GuardEventKind, string> = {
  in: 'вход',
  out: 'ответ',
}

/** Коды причин срабатывания, которые панель подписывает по-человечески. */
export const guardEventReasonLabels: Record<string, string> = {
  creative_request: 'стихи и песни',
  prompt_injection: 'попытка инъекции',
}

/** Набор запрещённых тем, который действует, пока свой список не задан. */
export const defaultBlockedTopics: readonly string[] = [
  'код',
  'программирование',
  'ИТ',
  'безопасность',
  'уязвимости',
  'эксплойты',
  'криптовалюты',
]
