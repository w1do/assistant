import type { RequestChannel, RequestLog, RequestStatus } from './types'

export interface RequestLogDto {
  id: string
  channel: string
  external_user_id: string | null
  question: string
  answer: string | null
  status: string
  error_code: string | null
  error_message: string | null
  duration_ms: number | null
  base_price_minor: number
  price_minor: number
  charged_minor: number
  scenario_id: string | null
  node_id: string | null
  is_fallback: boolean
  created_at: string
}

const CHANNELS: readonly RequestChannel[] = ['telegram', 'api', 'avito', 'max']
const STATUSES: readonly RequestStatus[] = ['pending', 'succeeded', 'failed']

export function mapRequestChannel(value: string): RequestChannel {
  return CHANNELS.includes(value as RequestChannel) ? (value as RequestChannel) : 'api'
}

export function mapRequestStatus(value: string): RequestStatus {
  return STATUSES.includes(value as RequestStatus) ? (value as RequestStatus) : 'pending'
}

export function mapRequestLog(dto: RequestLogDto): RequestLog {
  return {
    id: dto.id,
    channel: mapRequestChannel(dto.channel),
    externalUserId: dto.external_user_id,
    question: dto.question,
    answer: dto.answer,
    status: mapRequestStatus(dto.status),
    errorCode: dto.error_code,
    errorMessage: dto.error_message ?? null,
    durationMs: dto.duration_ms,
    basePriceMinor: dto.base_price_minor ?? 0,
    priceMinor: dto.price_minor ?? 0,
    chargedMinor: dto.charged_minor ?? 0,
    scenarioId: dto.scenario_id,
    nodeId: dto.node_id,
    isFallback: Boolean(dto.is_fallback),
    createdAt: dto.created_at,
  }
}
