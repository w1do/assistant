import {
  keepPreviousData,
  useMutation,
  useQueries,
  useQuery,
  useQueryClient,
} from '@tanstack/react-query'

import { isBroadcastActive } from '@/entities/broadcast'

import {
  cancelBroadcast,
  createBroadcast,
  fetchBotUser,
  listBotUserMessages,
  listBotUserTags,
  listBotUsers,
  listBroadcasts,
  updateBotUserTags,
  type CreateBroadcastPayload,
} from './api'
import type { BotUsersFilters } from './lib/user-filters'

export const botUserKeys = {
  all: ['bot-users'] as const,
  list: (workspaceId: string, assistantId: string, filters: BotUsersFilters) =>
    [...botUserKeys.all, 'list', workspaceId, assistantId, filters] as const,
  tags: (workspaceId: string, assistantId: string) =>
    [...botUserKeys.all, 'tags', workspaceId, assistantId] as const,
  detail: (workspaceId: string, assistantId: string, userId: string) =>
    [...botUserKeys.all, 'detail', workspaceId, assistantId, userId] as const,
  messages: (workspaceId: string, assistantId: string, userId: string) =>
    [...botUserKeys.all, 'messages', workspaceId, assistantId, userId] as const,
  summary: (workspaceId: string, assistantId: string) =>
    [...botUserKeys.all, 'summary', workspaceId, assistantId] as const,
}

export const broadcastKeys = {
  all: ['broadcasts'] as const,
  list: (workspaceId: string, assistantId: string) =>
    [...broadcastKeys.all, 'list', workspaceId, assistantId] as const,
}

export function useBotUsers(
  workspaceId: string,
  assistantId: string,
  filters: BotUsersFilters,
  enabled = true,
) {
  return useQuery({
    queryKey: botUserKeys.list(workspaceId, assistantId, filters),
    queryFn: () => listBotUsers(workspaceId, assistantId, filters),
    enabled,
    placeholderData: keepPreviousData,
  })
}

export function useBotUserTags(workspaceId: string, assistantId: string, enabled = true) {
  return useQuery({
    queryKey: botUserKeys.tags(workspaceId, assistantId),
    queryFn: () => listBotUserTags(workspaceId, assistantId),
    enabled,
  })
}

export function useBotUser(
  workspaceId: string,
  assistantId: string,
  userId: string | null,
) {
  return useQuery({
    queryKey: botUserKeys.detail(workspaceId, assistantId, userId ?? ''),
    queryFn: () => fetchBotUser(workspaceId, assistantId, userId as string),
    enabled: Boolean(userId),
  })
}

export function useBotUserMessages(
  workspaceId: string,
  assistantId: string,
  userId: string | null,
  enabled = true,
) {
  return useQuery({
    queryKey: botUserKeys.messages(workspaceId, assistantId, userId ?? ''),
    queryFn: () => listBotUserMessages(workspaceId, assistantId, userId as string),
    enabled: Boolean(userId) && enabled,
  })
}

export function useUpdateBotUserTags(workspaceId: string, assistantId: string) {
  const queryClient = useQueryClient()

  return useMutation({
    mutationFn: ({ userId, tags }: { userId: string; tags: string[] }) =>
      updateBotUserTags(workspaceId, assistantId, userId, tags),
    onSuccess: (user) => {
      queryClient.setQueryData(
        botUserKeys.detail(workspaceId, assistantId, user.id),
        user,
      )
      void queryClient.invalidateQueries({ queryKey: botUserKeys.all })
    },
  })
}

export function useBroadcasts(workspaceId: string, assistantId: string, enabled = true) {
  return useQuery({
    queryKey: broadcastKeys.list(workspaceId, assistantId),
    queryFn: () => listBroadcasts(workspaceId, assistantId),
    enabled,
    refetchInterval: (query) => {
      const broadcasts = query.state.data
      return broadcasts?.some((broadcast) => isBroadcastActive(broadcast.status))
        ? 3000
        : false
    },
  })
}

export function useCreateBroadcast(workspaceId: string, assistantId: string) {
  const queryClient = useQueryClient()

  return useMutation({
    mutationFn: (payload: CreateBroadcastPayload) =>
      createBroadcast(workspaceId, assistantId, payload),
    onSuccess: () => {
      void queryClient.invalidateQueries({
        queryKey: broadcastKeys.list(workspaceId, assistantId),
      })
    },
  })
}

export function useCancelBroadcast(workspaceId: string, assistantId: string) {
  const queryClient = useQueryClient()

  return useMutation({
    mutationFn: (broadcastId: string) =>
      cancelBroadcast(workspaceId, assistantId, broadcastId),
    onSuccess: () => {
      void queryClient.invalidateQueries({
        queryKey: broadcastKeys.list(workspaceId, assistantId),
      })
    },
  })
}

export function useWorkspaceBotUserStats(workspaceId: string, assistantIds: string[]) {
  return useQueries({
    queries: assistantIds.map((assistantId) => ({
      queryKey: botUserKeys.summary(workspaceId, assistantId),
      queryFn: () =>
        listBotUsers(workspaceId, assistantId, {
          tag: null,
          search: '',
          page: 1,
          pageSize: 200,
        }),
      staleTime: 60_000,
    })),
  })
}

export function useWorkspaceBroadcasts(workspaceId: string, assistantIds: string[]) {
  return useQueries({
    queries: assistantIds.map((assistantId) => ({
      queryKey: broadcastKeys.list(workspaceId, assistantId),
      queryFn: () => listBroadcasts(workspaceId, assistantId),
      staleTime: 30_000,
    })),
  })
}
