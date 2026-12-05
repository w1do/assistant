import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import type { WorkspaceRole } from '@/entities/workspace'

import {
  createWorkspace,
  createWorkspaceInvite,
  deleteWorkspaceInvite,
  deleteWorkspace,
  fetchWorkspace,
  listWorkspaceInvites,
  listWorkspaceMembers,
  listWorkspaces,
  updateWorkspace,
  type UpdateWorkspacePayload,
} from './api'

export const workspaceKeys = {
  all: ['workspaces'] as const,
  list: () => [...workspaceKeys.all, 'list'] as const,
  detail: (workspaceId: string) => [...workspaceKeys.all, 'detail', workspaceId] as const,
  members: (workspaceId: string) => [...workspaceKeys.all, 'members', workspaceId] as const,
  invites: (workspaceId: string) => [...workspaceKeys.all, 'invites', workspaceId] as const,
}

export function useWorkspaces() {
  return useQuery({
    queryKey: workspaceKeys.list(),
    queryFn: listWorkspaces,
  })
}

export function useWorkspace(workspaceId: string | undefined) {
  return useQuery({
    queryKey: workspaceKeys.detail(workspaceId ?? ''),
    queryFn: () => fetchWorkspace(workspaceId as string),
    enabled: Boolean(workspaceId),
  })
}

export function useCreateWorkspace() {
  const queryClient = useQueryClient()

  return useMutation({
    mutationFn: (name: string) => createWorkspace(name),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: workspaceKeys.all })
    },
  })
}

export function useUpdateWorkspace(workspaceId: string) {
  const queryClient = useQueryClient()

  return useMutation({
    mutationFn: (payload: UpdateWorkspacePayload) => updateWorkspace(workspaceId, payload),
    onSuccess: (workspace) => {
      queryClient.setQueryData(workspaceKeys.detail(workspaceId), workspace)
      void queryClient.invalidateQueries({ queryKey: workspaceKeys.list() })
    },
  })
}

export function useDeleteWorkspace(workspaceId: string) {
  const queryClient = useQueryClient()

  return useMutation({
    mutationFn: () => deleteWorkspace(workspaceId),
    onSuccess: () => {
      queryClient.removeQueries({ queryKey: workspaceKeys.detail(workspaceId) })
      void queryClient.invalidateQueries({ queryKey: workspaceKeys.list() })
    },
  })
}

export function useWorkspaceMembers(workspaceId: string) {
  return useQuery({
    queryKey: workspaceKeys.members(workspaceId),
    queryFn: () => listWorkspaceMembers(workspaceId),
  })
}

export function useWorkspaceInvites(workspaceId: string) {
  return useQuery({
    queryKey: workspaceKeys.invites(workspaceId),
    queryFn: () => listWorkspaceInvites(workspaceId),
  })
}

export function useCreateInvite(workspaceId: string) {
  const queryClient = useQueryClient()

  return useMutation({
    mutationFn: (payload: { email: string; role: WorkspaceRole }) =>
      createWorkspaceInvite(workspaceId, payload),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: workspaceKeys.invites(workspaceId) })
    },
  })
}

export function useDeleteInvite(workspaceId: string) {
  const queryClient = useQueryClient()

  return useMutation({
    mutationFn: (inviteId: string) => deleteWorkspaceInvite(workspaceId, inviteId),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: workspaceKeys.invites(workspaceId) })
    },
  })
}
