import type { RequestChannel, RequestStatus } from '@/entities/request-log'

export interface RequestLogsFilters {
  channel: RequestChannel | null
  status: RequestStatus | null
  page: number
  pageSize: number
}

export const DEFAULT_REQUEST_LOGS_PAGE_SIZE = 25

export function buildRequestLogsQuery(filters: RequestLogsFilters): string {
  const params = new URLSearchParams()

  if (filters.channel) {
    params.set('channel', filters.channel)
  }
  if (filters.status) {
    params.set('status', filters.status)
  }

  params.set('page', String(filters.page))
  params.set('page_size', String(filters.pageSize))

  return params.toString()
}
