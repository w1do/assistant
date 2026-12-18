import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'

import {
  assistantKeys,
  createAssistant,
  deleteAssistant,
  duplicateAssistant,
  fetchGuardEvents,
  sendTestChatMessage,
  setAssistantActive,
  testTelegram,
  uploadAssistantAvatar,
  validateBotToken,
  type Assistant,
  type AssistantCreateInput,
  type TestChatMessage,
} from '@/entities/assistant'
import { getErrorMessage } from '@/shared/api/errors'

export { useAssistant, useAssistants, useUpdateAssistant } from '@/entities/assistant'

export function useAssistantGuardEvents(workspaceId: string, assistantId: string) {
  return useQuery({
    queryKey: assistantKeys.guardEvents(workspaceId, assistantId),
    queryFn: () => fetchGuardEvents(workspaceId, assistantId),
  })
}

export function useCreateAssistant(workspaceId: string) {
  const queryClient = useQueryClient()

  return useMutation({
    mutationFn: (input: AssistantCreateInput) => createAssistant(workspaceId, input),
    onSuccess: (assistant) => {
      queryClient.setQueryData(assistantKeys.detail(workspaceId, assistant.id), assistant)
      void queryClient.invalidateQueries({ queryKey: assistantKeys.list(workspaceId) })
    },
  })
}

export function useDeleteAssistant(workspaceId: string) {
  const queryClient = useQueryClient()

  return useMutation({
    mutationFn: (assistantId: string) => deleteAssistant(workspaceId, assistantId),
    onSuccess: (_data, assistantId) => {
      queryClient.removeQueries({
        queryKey: assistantKeys.detail(workspaceId, assistantId),
      })
      void queryClient.invalidateQueries({ queryKey: assistantKeys.list(workspaceId) })
    },
  })
}

export function useDuplicateAssistant(workspaceId: string) {
  const queryClient = useQueryClient()

  return useMutation({
    mutationFn: (assistantId: string) => duplicateAssistant(workspaceId, assistantId),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: assistantKeys.list(workspaceId) })
    },
  })
}

interface ToggleVariables {
  assistantId: string
  active: boolean
}

export function useSetAssistantActive(workspaceId: string) {
  const queryClient = useQueryClient()

  return useMutation({
    mutationFn: ({ assistantId, active }: ToggleVariables) =>
      setAssistantActive(workspaceId, assistantId, active),
    onMutate: async ({ assistantId, active }) => {
      const listKey = assistantKeys.list(workspaceId)
      const detailKey = assistantKeys.detail(workspaceId, assistantId)

      await queryClient.cancelQueries({ queryKey: listKey })
      const previousList = queryClient.getQueryData<Assistant[]>(listKey)
      const previousDetail = queryClient.getQueryData<Assistant>(detailKey)

      if (previousList) {
        queryClient.setQueryData<Assistant[]>(
          listKey,
          previousList.map((assistant) =>
            assistant.id === assistantId ? { ...assistant, isActive: active } : assistant,
          ),
        )
      }
      if (previousDetail) {
        queryClient.setQueryData<Assistant>(detailKey, { ...previousDetail, isActive: active })
      }

      return { previousList, previousDetail }
    },
    onError: (error, { assistantId }, context) => {
      if (context?.previousList) {
        queryClient.setQueryData(assistantKeys.list(workspaceId), context.previousList)
      }
      if (context?.previousDetail) {
        queryClient.setQueryData(
          assistantKeys.detail(workspaceId, assistantId),
          context.previousDetail,
        )
      }
      toast.error('Не удалось переключить ассистента', {
        description: getErrorMessage(error),
      })
    },
    onSettled: () => {
      void queryClient.invalidateQueries({ queryKey: assistantKeys.list(workspaceId) })
    },
  })
}

export function useValidateBotToken(workspaceId: string, assistantId?: string) {
  return useMutation({
    mutationFn: (botToken: string) => validateBotToken(workspaceId, botToken, assistantId),
  })
}

export function useUploadAssistantAvatar(workspaceId: string, assistantId: string) {
  const queryClient = useQueryClient()

  return useMutation({
    mutationFn: (file: File) => uploadAssistantAvatar(workspaceId, assistantId, file),
    onSuccess: () => {
      void queryClient.invalidateQueries({
        queryKey: assistantKeys.detail(workspaceId, assistantId),
      })
      void queryClient.invalidateQueries({ queryKey: assistantKeys.list(workspaceId) })
    },
  })
}

export function useTestChat(workspaceId: string, assistantId: string) {
  return useMutation({
    mutationFn: ({ message, history }: { message: string; history: TestChatMessage[] }) =>
      sendTestChatMessage(workspaceId, assistantId, message, history),
  })
}

export function useTestTelegram(workspaceId: string, assistantId: string) {
  return useMutation({
    mutationFn: () => testTelegram(workspaceId, assistantId),
  })
}
