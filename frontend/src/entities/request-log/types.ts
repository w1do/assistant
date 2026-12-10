export type RequestChannel = 'telegram' | 'api' | 'avito' | 'max'
export type RequestStatus = 'pending' | 'succeeded' | 'failed'

export interface RequestLog {
  id: string
  channel: RequestChannel
  externalUserId: string | null
  question: string
  answer: string | null
  status: RequestStatus
  errorCode: string | null
  errorMessage: string | null
  durationMs: number | null
  basePriceMinor: number
  priceMinor: number
  chargedMinor: number
  scenarioId: string | null
  nodeId: string | null
  isFallback: boolean
  createdAt: string
}

export const requestChannelLabels: Record<RequestChannel, string> = {
  telegram: 'Telegram',
  api: 'API',
  avito: 'Avito',
  max: 'MAX',
}

export const requestStatusLabels: Record<RequestStatus, string> = {
  pending: 'В обработке',
  succeeded: 'Успешно',
  failed: 'Ошибка',
}
