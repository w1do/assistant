import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { workspaceKeys } from '@/features/workspaces/hooks'

import { acceptInvite, fetchInvite } from './api'

export const inviteKeys = {
  all: ['invite'] as const,
  byToken: (token: string) => [...inviteKeys.all, token] as const,
}

export function useInvite(token: string | undefined) {
  return useQuery({
    queryKey: inviteKeys.byToken(token ?? ''),
    queryFn: () => fetchInvite(token as string),
    enabled: Boolean(token),
    retry: false,
  })
}

export function useAcceptInvite(token: string) {
  const queryClient = useQueryClient()

  return useMutation({
    mutationFn: () => acceptInvite(token),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: workspaceKeys.all })
    },
  })
}
