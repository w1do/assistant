import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { createApiKey, listApiKeys, revokeApiKey, rotateApiKey } from './api'

export const apiKeyKeys = {
  all: ['api-keys'] as const,
  list: (workspaceId: string, assistantId: string) =>
    [...apiKeyKeys.all, workspaceId, assistantId] as const,
}

export function useApiKeys(workspaceId: string, assistantId: string) {
  return useQuery({
    queryKey: apiKeyKeys.list(workspaceId, assistantId),
    queryFn: () => listApiKeys(workspaceId, assistantId),
  })
}

export function useCreateApiKey(workspaceId: string, assistantId: string) {
  const queryClient = useQueryClient()

  return useMutation({
    mutationFn: () => createApiKey(workspaceId, assistantId),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: apiKeyKeys.list(workspaceId, assistantId) })
    },
  })
}

export function useRotateApiKey(workspaceId: string, assistantId: string) {
  const queryClient = useQueryClient()

  return useMutation({
    mutationFn: () => rotateApiKey(workspaceId, assistantId),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: apiKeyKeys.list(workspaceId, assistantId) })
    },
  })
}

export function useRevokeApiKey(workspaceId: string, assistantId: string) {
  const queryClient = useQueryClient()

  return useMutation({
    mutationFn: (keyId: string) => revokeApiKey(workspaceId, assistantId, keyId),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: apiKeyKeys.list(workspaceId, assistantId) })
    },
  })
}
