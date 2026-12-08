export type LeadChannel = 'telegram' | 'api' | 'avito' | 'max'
export type LeadSource = 'chat' | 'scenario'
export type LeadStatus = 'new' | 'confirmed' | 'declined'
export type LeadDeliveryStatus = 'pending' | 'delivered' | 'partial' | 'failed' | 'no_admins'

export interface LeadDeliveryError {
  chatId: number | null
  error: string
}

export interface Lead {
  id: string
  workspaceId: string
  assistantId: string
  botUserId: string | null
  conversationId: string | null
  channel: LeadChannel
  externalUserId: string
  source: LeadSource
  clientName: string | null
  contact: string | null
  service: string | null
  preferredTime: string | null
  comment: string | null
  details: Record<string, unknown>
  status: LeadStatus
  deliveryStatus: LeadDeliveryStatus
  deliveredCount: number
  deliveryErrors: LeadDeliveryError[]
  decidedBy: number | null
  createdAt: string
  updatedAt: string
  deliveredAt: string | null
}

export const leadChannelLabels: Record<LeadChannel, string> = {
  telegram: 'Telegram',
  api: 'API',
  avito: 'Авито',
  max: 'MAX',
}

export const leadSourceLabels: Record<LeadSource, string> = {
  chat: 'Диалог',
  scenario: 'Сценарий',
}

export const leadStatusLabels: Record<LeadStatus, string> = {
  new: 'Новая',
  confirmed: 'Подтверждена',
  declined: 'Отклонена',
}

export const leadDeliveryStatusLabels: Record<LeadDeliveryStatus, string> = {
  pending: 'Не отправлена',
  delivered: 'Доставлена',
  partial: 'Частично',
  failed: 'Ошибка доставки',
  no_admins: 'Нет администраторов',
}

/** Ошибка доставки одной карточки: администратор и ответ Telegram. */
export function formatDeliveryError(error: LeadDeliveryError): string {
  return error.chatId === null ? error.error : `Администратор ${error.chatId}: ${error.error}`
}

/** Короткое пояснение к бейджу доставки: что именно пошло не так. */
export function leadDeliveryIssue(lead: Lead): string | null {
  if (lead.deliveryStatus === 'no_admins') {
    return 'Не заданы администраторы'
  }
  if (lead.deliveryStatus !== 'failed' && lead.deliveryStatus !== 'partial') {
    return null
  }

  const [first] = lead.deliveryErrors
  return first ? formatDeliveryError(first) : 'Причина не указана'
}
