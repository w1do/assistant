import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import {
  createPromoCode,
  deletePromoCode,
  fetchBillingSettings,
  listAdminAccounts,
  listPromoCodes,
  topUpBalance,
  updatePromoCode,
  updateRequestPrice,
  type BalanceTopUpPayload,
  type PromoCodePayload,
} from './api'

export const adminKeys = {
  all: ['admin'] as const,
  billingSettings: () => [...adminKeys.all, 'billing-settings'] as const,
  accounts: (search: string, page: number, pageSize: number) =>
    [...adminKeys.all, 'accounts', search, page, pageSize] as const,
  promoCodes: () => [...adminKeys.all, 'promo-codes'] as const,
}

export function useBillingSettings() {
  return useQuery({
    queryKey: adminKeys.billingSettings(),
    queryFn: fetchBillingSettings,
  })
}

export function useUpdateRequestPrice() {
  const queryClient = useQueryClient()

  return useMutation({
    mutationFn: (requestPriceMinor: number) => updateRequestPrice(requestPriceMinor),
    onSuccess: (settings) => {
      queryClient.setQueryData(adminKeys.billingSettings(), settings)
      void queryClient.invalidateQueries({ queryKey: ['billing'] })
    },
  })
}

export function useAdminAccounts(search: string, page: number, pageSize: number) {
  return useQuery({
    queryKey: adminKeys.accounts(search, page, pageSize),
    queryFn: () => listAdminAccounts(search, page, pageSize),
    placeholderData: (previous) => previous,
  })
}

export function useTopUpBalance() {
  const queryClient = useQueryClient()

  return useMutation({
    mutationFn: ({ workspaceId, payload }: { workspaceId: string; payload: BalanceTopUpPayload }) =>
      topUpBalance(workspaceId, payload),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: [...adminKeys.all, 'accounts'] })
    },
  })
}

export function usePromoCodes() {
  return useQuery({
    queryKey: adminKeys.promoCodes(),
    queryFn: listPromoCodes,
  })
}

export function useCreatePromoCode() {
  const queryClient = useQueryClient()

  return useMutation({
    mutationFn: (payload: PromoCodePayload) => createPromoCode(payload),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: adminKeys.promoCodes() })
    },
  })
}

export function useUpdatePromoCode() {
  const queryClient = useQueryClient()

  return useMutation({
    mutationFn: ({ promoId, payload }: { promoId: string; payload: PromoCodePayload }) =>
      updatePromoCode(promoId, payload),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: adminKeys.promoCodes() })
    },
  })
}

export function useDeletePromoCode() {
  const queryClient = useQueryClient()

  return useMutation({
    mutationFn: (promoId: string) => deletePromoCode(promoId),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: adminKeys.promoCodes() })
    },
  })
}
