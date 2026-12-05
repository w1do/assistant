export type BroadcastStatus =
  | 'draft'
  | 'queued'
  | 'sending'
  | 'done'
  | 'failed'
  | 'cancelled'

export interface Broadcast {
  id: string
  assistantId: string
  tag: string | null
  text: string
  status: BroadcastStatus
  total: number
  sent: number
  failed: number
  blocked: number
  createdAt: string
  startedAt: string | null
  finishedAt: string | null
}

export const broadcastStatusLabels: Record<BroadcastStatus, string> = {
  draft: 'Черновик',
  queued: 'В очереди',
  sending: 'Отправляется',
  done: 'Завершена',
  failed: 'Ошибка',
  cancelled: 'Отменена',
}

export function isBroadcastActive(status: BroadcastStatus): boolean {
  return status === 'queued' || status === 'sending'
}

export function broadcastProgress(broadcast: Broadcast): number {
  if (broadcast.total <= 0) {
    return 0
  }
  const processed = broadcast.sent + broadcast.failed + broadcast.blocked
  return Math.min(Math.round((processed / broadcast.total) * 100), 100)
}
