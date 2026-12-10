import type {
  Lead,
  LeadChannel,
  LeadDeliveryError,
  LeadDeliveryStatus,
  LeadSource,
  LeadStatus,
} from './types'

export interface LeadDto {
  id: string
  workspace_id: string
  assistant_id: string
  bot_user_id: string | null
  conversation_id: string | null
  channel: string
  external_user_id: string
  source: string
  client_name: string | null
  contact: string | null
  service: string | null
  preferred_time: string | null
  comment: string | null
  details: unknown
  status: string
  delivery_status: string
  delivered_count: number | null
  delivery_errors: unknown
  decided_by: number | null
  created_at: string
  updated_at: string
  delivered_at: string | null
}

const CHANNELS: readonly LeadChannel[] = ['telegram', 'api', 'avito', 'max']
const SOURCES: readonly LeadSource[] = ['chat', 'scenario']
const STATUSES: readonly LeadStatus[] = ['new', 'done']
/**
 * Статусы прежней модели: заявку уже разобрали, поэтому в новой это «Обработана».
 * Приходят из кеша панели и от ещё не обновлённого бэкенда.
 */
const LEGACY_DONE_STATUSES: readonly string[] = ['confirmed', 'declined']
const DELIVERY_STATUSES: readonly LeadDeliveryStatus[] = [
  'pending',
  'delivered',
  'partial',
  'failed',
  'no_admins',
]

export function mapLeadChannel(value: string): LeadChannel {
  return CHANNELS.includes(value as LeadChannel) ? (value as LeadChannel) : 'telegram'
}

export function mapLeadSource(value: string): LeadSource {
  return SOURCES.includes(value as LeadSource) ? (value as LeadSource) : 'chat'
}

export function mapLeadStatus(value: string): LeadStatus {
  if (STATUSES.includes(value as LeadStatus)) {
    return value as LeadStatus
  }

  return LEGACY_DONE_STATUSES.includes(value) ? 'done' : 'new'
}

export function mapLeadDeliveryStatus(value: string): LeadDeliveryStatus {
  return DELIVERY_STATUSES.includes(value as LeadDeliveryStatus)
    ? (value as LeadDeliveryStatus)
    : 'pending'
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

function mapDeliveryErrors(value: unknown): LeadDeliveryError[] {
  if (!Array.isArray(value)) {
    return []
  }

  return value.flatMap((item) => {
    if (!isRecord(item)) {
      return []
    }

    const chatId = typeof item.chat_id === 'number' ? item.chat_id : null
    const error = typeof item.error === 'string' ? item.error : 'сбой отправки'

    return [{ chatId, error }]
  })
}

export function mapLead(dto: LeadDto): Lead {
  return {
    id: dto.id,
    workspaceId: dto.workspace_id,
    assistantId: dto.assistant_id,
    botUserId: dto.bot_user_id,
    conversationId: dto.conversation_id,
    channel: mapLeadChannel(dto.channel),
    externalUserId: dto.external_user_id,
    source: mapLeadSource(dto.source),
    clientName: dto.client_name,
    contact: dto.contact,
    service: dto.service,
    preferredTime: dto.preferred_time,
    comment: dto.comment,
    details: isRecord(dto.details) ? dto.details : {},
    status: mapLeadStatus(dto.status),
    deliveryStatus: mapLeadDeliveryStatus(dto.delivery_status),
    deliveredCount: dto.delivered_count ?? 0,
    deliveryErrors: mapDeliveryErrors(dto.delivery_errors),
    decidedBy: dto.decided_by,
    createdAt: dto.created_at,
    updatedAt: dto.updated_at,
    deliveredAt: dto.delivered_at,
  }
}
