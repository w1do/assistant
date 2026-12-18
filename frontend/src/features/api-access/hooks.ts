import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import type { ApiKeyCreated, ApiKeyScope } from '@/entities/api-key'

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

export function useCreateApiKey(
  workspaceId: string,
  assistantId: string,
  onRevealed: (created: ApiKeyCreated) => void,
) {
  const queryClient = useQueryClient()

  return useMutation({
    mutationFn: async (scopes?: ApiKeyScope[]) => {
      onRevealed(await createApiKey(workspaceId, assistantId, scopes))
    },
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: apiKeyKeys.list(workspaceId, assistantId) })
    },
  })
}

export function useRotateApiKey(
  workspaceId: string,
  assistantId: string,
  onRevealed: (created: ApiKeyCreated) => void,
) {
  const queryClient = useQueryClient()

  return useMutation({
    mutationFn: async (scopes?: ApiKeyScope[]) => {
      onRevealed(await rotateApiKey(workspaceId, assistantId, scopes))
    },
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
