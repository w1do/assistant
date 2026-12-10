import {
  mapAssistant,
  mapGuardEvent,
  mapValidateBotToken,
  mapWebhookStatus,
  type AssistantDto,
  type AssistantUpdateInput,
  type AssistantCreateInput,
  type GuardEvent,
  type GuardEventDto,
  type WebhookStatus,
  type ValidateBotTokenDto,
} from '@/entities/assistant'
import type { Assistant } from '@/entities/assistant'
import { endpoints } from '@/shared/api/endpoints'
import { request } from '@/shared/api/http-client'

interface AssistantPayloadDto {
  name?: string
  bot_token?: string
  admin_ids?: number[]
  system_prompt?: string
  tone?: string
  language?: string
  strict_mode?: boolean
  topic_scope?: string | null
  blocked_topics?: string[]
  reactivation_enabled?: boolean
  reactivation_days?: number
  reactivation_text?: string
  api_enabled?: boolean
}

function mapCreatePayload(input: AssistantCreateInput): AssistantPayloadDto {
  return {
    name: input.name,
    ...(input.botToken ? { bot_token: input.botToken } : {}),
    ...(input.adminIds !== undefined ? { admin_ids: input.adminIds } : {}),
    ...(input.systemPrompt !== undefined ? { system_prompt: input.systemPrompt } : {}),
    ...(input.tone !== undefined ? { tone: input.tone } : {}),
    ...(input.language !== undefined ? { language: input.language } : {}),
    ...(input.strictMode !== undefined ? { strict_mode: input.strictMode } : {}),
    ...(input.topicScope !== undefined ? { topic_scope: input.topicScope } : {}),
    ...(input.blockedTopics !== undefined ? { blocked_topics: input.blockedTopics } : {}),
  }
}

function mapUpdatePayload(input: AssistantUpdateInput): AssistantPayloadDto {
  return {
    ...(input.name !== undefined ? { name: input.name } : {}),
    ...(input.botToken ? { bot_token: input.botToken } : {}),
    ...(input.adminIds !== undefined ? { admin_ids: input.adminIds } : {}),
    ...(input.systemPrompt !== undefined ? { system_prompt: input.systemPrompt } : {}),
    ...(input.tone !== undefined ? { tone: input.tone } : {}),
    ...(input.language !== undefined ? { language: input.language } : {}),
    ...(input.strictMode !== undefined ? { strict_mode: input.strictMode } : {}),
    ...(input.topicScope !== undefined ? { topic_scope: input.topicScope } : {}),
    ...(input.blockedTopics !== undefined ? { blocked_topics: input.blockedTopics } : {}),
    ...(input.reactivationEnabled !== undefined
      ? { reactivation_enabled: input.reactivationEnabled }
      : {}),
    ...(input.reactivationDays !== undefined ? { reactivation_days: input.reactivationDays } : {}),
    ...(input.reactivationText !== undefined ? { reactivation_text: input.reactivationText } : {}),
    ...(input.apiEnabled !== undefined ? { api_enabled: input.apiEnabled } : {}),
  }
}

export async function listAssistants(workspaceId: string): Promise<Assistant[]> {
  const data = await request<AssistantDto[]>(endpoints.assistants.list(workspaceId))
  return data.map(mapAssistant)
}

export async function fetchAssistant(workspaceId: string, assistantId: string): Promise<Assistant> {
  const data = await request<AssistantDto>(endpoints.assistants.byId(workspaceId, assistantId))
  return mapAssistant(data)
}

export async function createAssistant(
  workspaceId: string,
  input: AssistantCreateInput,
): Promise<Assistant> {
  const data = await request<AssistantDto>(endpoints.assistants.list(workspaceId), {
    method: 'POST',
    body: mapCreatePayload(input),
  })

  return mapAssistant(data)
}

export async function updateAssistant(
  workspaceId: string,
  assistantId: string,
  input: AssistantUpdateInput,
): Promise<Assistant> {
  const data = await request<AssistantDto>(endpoints.assistants.byId(workspaceId, assistantId), {
    method: 'PATCH',
    body: mapUpdatePayload(input),
  })

  return mapAssistant(data)
}

export async function deleteAssistant(workspaceId: string, assistantId: string): Promise<void> {
  await request<void>(`${endpoints.assistants.byId(workspaceId, assistantId)}?confirm=true`, {
    method: 'DELETE',
  })
}

export async function duplicateAssistant(
  workspaceId: string,
  assistantId: string,
): Promise<Assistant> {
  const data = await request<AssistantDto>(
    endpoints.assistants.duplicate(workspaceId, assistantId),
    { method: 'POST' },
  )

  return mapAssistant(data)
}

export async function setAssistantActive(
  workspaceId: string,
  assistantId: string,
  active: boolean,
): Promise<void> {
  const path = active
    ? endpoints.assistants.activate(workspaceId, assistantId)
    : endpoints.assistants.deactivate(workspaceId, assistantId)
  await request<unknown>(path, { method: 'POST' })
}

export async function uploadAssistantAvatar(
  workspaceId: string,
  assistantId: string,
  file: File,
): Promise<Assistant | null> {
  const formData = new FormData()
  formData.append('file', file)

  const data = await request<AssistantDto | undefined>(
    endpoints.assistants.avatar(workspaceId, assistantId),
    { method: 'POST', body: formData },
  )

  return data ? mapAssistant(data) : null
}

export interface ValidatedBot {
  ok: boolean
  botUsername: string | null
  botId: number | null
  error: string | null
}

export async function validateBotToken(
  workspaceId: string,
  botToken: string,
  assistantId?: string,
): Promise<ValidatedBot> {
  const data = await request<ValidateBotTokenDto>(
    endpoints.assistants.validateToken(workspaceId, assistantId),
    { method: 'POST', body: { bot_token: botToken } },
  )

  return mapValidateBotToken(data)
}

export interface TestChatSource {
  filename: string
  page: number | null
  score: number | null
}

export interface TestChatResult {
  answer: string
  sources: TestChatSource[]
  fallback: boolean
  escalated: boolean
}

export interface TestChatMessage {
  role: 'user' | 'assistant'
  content: string
}

interface TestChatDto {
  answer: string
  sources?: { filename: string; page: number | null; score: number | null }[]
  fallback?: boolean
  escalated?: boolean
}

export async function sendTestChatMessage(
  workspaceId: string,
  assistantId: string,
  message: string,
  history: TestChatMessage[],
): Promise<TestChatResult> {
  const data = await request<TestChatDto>(endpoints.assistants.testChat(workspaceId, assistantId), {
    method: 'POST',
    body: { message, history },
  })

  return {
    answer: data.answer,
    sources: data.sources ?? [],
    fallback: Boolean(data.fallback),
    escalated: Boolean(data.escalated),
  }
}

/** Сколько последних срабатываний гардов показывает панель. */
export const GUARD_EVENTS_LIMIT = 50

export async function fetchGuardEvents(
  workspaceId: string,
  assistantId: string,
): Promise<GuardEvent[]> {
  const data = await request<GuardEventDto[]>(
    `${endpoints.assistants.guardEvents(workspaceId, assistantId)}?limit=${GUARD_EVENTS_LIMIT}`,
  )

  return data.map(mapGuardEvent)
}

export interface TestTelegramResult {
  ok: boolean
  deliveredTo: number[]
  failed: { chatId: number; error: string }[]
  webhookUrl: string | null
  pendingUpdateCount: number
  lastErrorMessage: string | null
  webhookStatus: WebhookStatus
}

export async function testTelegram(
  workspaceId: string,
  assistantId: string,
): Promise<TestTelegramResult> {
  const data = await request<{
    ok: boolean
    delivered_to?: number[]
    failed?: { chat_id: number; error: string }[]
    webhook_url?: string | null
    pending_update_count?: number
    last_error_message?: string | null
    webhook_status?: string
  }>(
    endpoints.assistants.testTelegram(workspaceId, assistantId),
    { method: 'POST' },
  )

  return {
    ok: Boolean(data.ok),
    deliveredTo: data.delivered_to ?? [],
    failed: (data.failed ?? []).map((failure) => ({
      chatId: failure.chat_id,
      error: failure.error,
    })),
    webhookUrl: data.webhook_url ?? null,
    pendingUpdateCount: data.pending_update_count ?? 0,
    lastErrorMessage: data.last_error_message ?? null,
    webhookStatus: mapWebhookStatus(data.webhook_status ?? 'none'),
  }
}
