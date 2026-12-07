import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { activatePromoCode, fetchWorkspaceBilling, listBillingTransactions } from './api'

export const billingKeys = {
  all: ['billing'] as const,
  workspace: (workspaceId: string) => [...billingKeys.all, 'workspace', workspaceId] as const,
  transactions: (workspaceId: string, page: number, pageSize: number) =>
    [...billingKeys.all, 'transactions', workspaceId, page, pageSize] as const,
}

export function useWorkspaceBilling(workspaceId: string) {
  return useQuery({
    queryKey: billingKeys.workspace(workspaceId),
    queryFn: () => fetchWorkspaceBilling(workspaceId),
  })
}

export function useBillingTransactions(workspaceId: string, page: number, pageSize: number) {
  return useQuery({
    queryKey: billingKeys.transactions(workspaceId, page, pageSize),
    queryFn: () => listBillingTransactions(workspaceId, page, pageSize),
    placeholderData: (previous) => previous,
  })
}

export function useActivatePromoCode(workspaceId: string) {
  const queryClient = useQueryClient()

  return useMutation({
    mutationFn: (code: string) => activatePromoCode(workspaceId, code),
    onSuccess: (billing) => {
      queryClient.setQueryData(billingKeys.workspace(workspaceId), billing)
    },
  })
}
