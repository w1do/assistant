import type { RequestLog } from '@/entities/request-log'
import { mapRequestLog, type RequestLogDto } from '@/entities/request-log/mappers'
import { endpoints } from '@/shared/api/endpoints'
import { request } from '@/shared/api/http-client'

import { buildRequestLogsQuery, type RequestLogsFilters } from './lib/filters'

export async function listRequestLogs(
  workspaceId: string,
  assistantId: string,
  filters: RequestLogsFilters,
): Promise<RequestLog[]> {
  const query = buildRequestLogsQuery(filters)
  const data = await request<RequestLogDto[]>(
    `${endpoints.requestLogs(workspaceId, assistantId)}?${query}`,
  )

  return data.map(mapRequestLog)
}
