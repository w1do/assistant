import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { fetchAssistant, listAssistants, updateAssistant } from './api'
import type { AssistantUpdateInput } from './types'

export const assistantKeys = {
  all: ['assistants'] as const,
  list: (workspaceId: string) => [...assistantKeys.all, 'list', workspaceId] as const,
  detail: (workspaceId: string, assistantId: string) =>
    [...assistantKeys.all, 'detail', workspaceId, assistantId] as const,
  guardEvents: (workspaceId: string, assistantId: string) =>
    [...assistantKeys.all, 'guard-events', workspaceId, assistantId] as const,
}

export function useAssistants(workspaceId: string) {
  return useQuery({
    queryKey: assistantKeys.list(workspaceId),
    queryFn: () => listAssistants(workspaceId),
  })
}

export function useAssistant(workspaceId: string | undefined, assistantId: string | undefined) {
  return useQuery({
    queryKey: assistantKeys.detail(workspaceId ?? '', assistantId ?? ''),
    queryFn: () => fetchAssistant(workspaceId as string, assistantId as string),
    enabled: Boolean(workspaceId && assistantId),
  })
}

export function useUpdateAssistant(workspaceId: string, assistantId: string) {
  const queryClient = useQueryClient()

  return useMutation({
    mutationFn: (input: AssistantUpdateInput) => updateAssistant(workspaceId, assistantId, input),
    onSuccess: (assistant) => {
      queryClient.setQueryData(assistantKeys.detail(workspaceId, assistantId), assistant)
      void queryClient.invalidateQueries({ queryKey: assistantKeys.list(workspaceId) })
    },
  })
}
