import { useQuery } from '@tanstack/react-query'

import { listRequestLogs } from './api'
import type { RequestLogsFilters } from './lib/filters'

export const requestLogKeys = {
  all: ['request-logs'] as const,
  list: (workspaceId: string, assistantId: string, filters: RequestLogsFilters) =>
    [
      ...requestLogKeys.all,
      workspaceId,
      assistantId,
      filters.channel ?? 'all',
      filters.status ?? 'all',
      filters.page,
      filters.pageSize,
    ] as const,
}

export function useRequestLogs(
  workspaceId: string,
  assistantId: string,
  filters: RequestLogsFilters,
) {
  return useQuery({
    queryKey: requestLogKeys.list(workspaceId, assistantId, filters),
    queryFn: () => listRequestLogs(workspaceId, assistantId, filters),
    placeholderData: (previous) => previous,
  })
}
