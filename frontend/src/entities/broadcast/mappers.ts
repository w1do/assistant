import type { Broadcast, BroadcastStatus } from './types'

export interface BroadcastDto {
  id: string
  assistant_id: string
  tag: string | null
  text: string
  status: string
  total: number
  sent: number
  failed: number
  blocked: number
  created_at: string
  started_at: string | null
  finished_at: string | null
}

const STATUSES: readonly BroadcastStatus[] = [
  'draft',
  'queued',
  'sending',
  'done',
  'failed',
  'cancelled',
]

export function mapBroadcastStatus(value: string): BroadcastStatus {
  return STATUSES.includes(value as BroadcastStatus) ? (value as BroadcastStatus) : 'failed'
}

export function mapBroadcast(dto: BroadcastDto): Broadcast {
  return {
    id: dto.id,
    assistantId: dto.assistant_id,
    tag: dto.tag,
    text: dto.text,
    status: mapBroadcastStatus(dto.status),
    total: dto.total ?? 0,
    sent: dto.sent ?? 0,
    failed: dto.failed ?? 0,
    blocked: dto.blocked ?? 0,
    createdAt: dto.created_at,
    startedAt: dto.started_at,
    finishedAt: dto.finished_at,
  }
}
