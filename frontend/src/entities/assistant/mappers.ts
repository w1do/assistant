import type { components } from '@/shared/api/generated/schema'

import type {
  Assistant,
  AssistantLanguage,
  AssistantTone,
  GuardEvent,
  GuardEventKind,
  WebhookStatus,
} from './types'

export interface AssistantDto {
  id: string
  workspace_id: string
  name: string
  avatar_url: string | null
  telegram_bot_id?: number | null
  bot_token_masked: string | null
  bot_username: string | null
  admin_ids: number[]
  system_prompt: string
  tone: string
  language: string
  strict_mode?: boolean | null
  topic_scope?: string | null
  blocked_topics?: string[] | null
  is_active: boolean
  webhook_status: string
  webhook_error: string | null
  reactivation_enabled: boolean
  reactivation_days: number | null
  reactivation_text: string | null
  api_enabled: boolean
  documents_count?: number | null
  created_at: string
  updated_at: string
}

export type GuardEventDto = components['schemas']['GuardEventRead']

export interface ValidateBotTokenDto {
  ok: boolean
  bot_username: string | null
  bot_id: number | null
  error?: string | null
}

const TONES: readonly AssistantTone[] = ['friendly', 'formal', 'neutral', 'playful']
const LANGUAGES: readonly AssistantLanguage[] = ['ru', 'en', 'auto']
const WEBHOOK_STATUSES: readonly WebhookStatus[] = ['none', 'ok', 'error']
const GUARD_EVENT_KINDS: readonly GuardEventKind[] = ['in', 'out']

export function mapAssistantTone(value: string): AssistantTone {
  return TONES.includes(value as AssistantTone) ? (value as AssistantTone) : 'neutral'
}

export function mapAssistantLanguage(value: string): AssistantLanguage {
  return LANGUAGES.includes(value as AssistantLanguage) ? (value as AssistantLanguage) : 'auto'
}

export function mapWebhookStatus(value: string): WebhookStatus {
  return WEBHOOK_STATUSES.includes(value as WebhookStatus) ? (value as WebhookStatus) : 'none'
}

export function mapGuardEventKind(value: string): GuardEventKind {
  return GUARD_EVENT_KINDS.includes(value as GuardEventKind) ? (value as GuardEventKind) : 'in'
}

export function mapAssistant(dto: AssistantDto): Assistant {
  return {
    id: dto.id,
    workspaceId: dto.workspace_id,
    name: dto.name,
    avatarUrl: dto.avatar_url,
    telegramBotId: dto.telegram_bot_id ?? null,
    botTokenMasked: dto.bot_token_masked,
    botUsername: dto.bot_username,
    adminIds: (dto.admin_ids ?? []).map(Number).filter((id) => Number.isFinite(id)),
    systemPrompt: dto.system_prompt ?? '',
    tone: mapAssistantTone(dto.tone),
    language: mapAssistantLanguage(dto.language),
    // Строгий режим включён по умолчанию, если бэкенд ещё не отдаёт поле.
    strictMode: dto.strict_mode ?? true,
    topicScope: dto.topic_scope ?? null,
    blockedTopics: (dto.blocked_topics ?? []).filter(
      (topic) => typeof topic === 'string' && topic.trim() !== '',
    ),
    isActive: Boolean(dto.is_active),
    webhookStatus: mapWebhookStatus(dto.webhook_status),
    webhookError: dto.webhook_error,
    reactivationEnabled: Boolean(dto.reactivation_enabled),
    reactivationDays: dto.reactivation_days,
    reactivationText: dto.reactivation_text,
    apiEnabled: dto.api_enabled ?? true,
    documentsCount: typeof dto.documents_count === 'number' ? dto.documents_count : null,
    createdAt: dto.created_at,
    updatedAt: dto.updated_at,
  }
}

export function mapGuardEvent(dto: GuardEventDto): GuardEvent {
  return {
    id: dto.id,
    kind: mapGuardEventKind(dto.kind),
    reason: dto.reason ?? '',
    snippet: dto.snippet ?? '',
    createdAt: dto.created_at,
  }
}

export function mapValidateBotToken(dto: ValidateBotTokenDto) {
  return {
    ok: Boolean(dto.ok),
    botUsername: dto.bot_username,
    botId: dto.bot_id,
    error: dto.error ?? null,
  }
}
