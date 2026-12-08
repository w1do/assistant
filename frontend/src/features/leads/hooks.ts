import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import type { LeadStatus } from '@/entities/lead'

import { listLeads, resendLead, updateLeadStatus } from './api'
import type { LeadsFilters } from './lib/filters'

export const leadKeys = {
  all: ['leads'] as const,
  list: (workspaceId: string, assistantId: string, filters: LeadsFilters) =>
    [
      ...leadKeys.all,
      workspaceId,
      assistantId,
      filters.status ?? 'all',
      filters.deliveryStatus ?? 'all',
      filters.page,
      filters.pageSize,
    ] as const,
}

export function useLeads(workspaceId: string, assistantId: string, filters: LeadsFilters) {
  return useQuery({
    queryKey: leadKeys.list(workspaceId, assistantId, filters),
    queryFn: () => listLeads(workspaceId, assistantId, filters),
    placeholderData: (previous) => previous,
  })
}

export function useResendLead(workspaceId: string, assistantId: string) {
  const queryClient = useQueryClient()

  return useMutation({
    mutationFn: (leadId: string) => resendLead(workspaceId, assistantId, leadId),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: leadKeys.all })
    },
  })
}

export function useUpdateLeadStatus(workspaceId: string, assistantId: string) {
  const queryClient = useQueryClient()

  return useMutation({
    mutationFn: ({ leadId, status }: { leadId: string; status: LeadStatus }) =>
      updateLeadStatus(workspaceId, assistantId, leadId, status),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: leadKeys.all })
    },
  })
}
