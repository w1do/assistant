import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import type { AssistantModule } from '@/entities/module'

import {
  installWorkspaceModule,
  listAssistantModules,
  listWorkspaceModules,
  uninstallWorkspaceModule,
  updateAssistantModule,
  type AssistantModulePayload,
} from './api'

export const moduleKeys = {
  all: ['modules'] as const,
  catalog: (workspaceId: string) => [...moduleKeys.all, 'catalog', workspaceId] as const,
  assistant: (workspaceId: string, assistantId: string) =>
    [...moduleKeys.all, 'assistant', workspaceId, assistantId] as const,
}

export function useWorkspaceModules(workspaceId: string | undefined) {
  return useQuery({
    queryKey: moduleKeys.catalog(workspaceId ?? ''),
    queryFn: () => listWorkspaceModules(workspaceId as string),
    enabled: Boolean(workspaceId),
  })
}

export function useAssistantModules(
  workspaceId: string | undefined,
  assistantId: string | undefined,
) {
  return useQuery({
    queryKey: moduleKeys.assistant(workspaceId ?? '', assistantId ?? ''),
    queryFn: () => listAssistantModules(workspaceId as string, assistantId as string),
    enabled: Boolean(workspaceId && assistantId),
  })
}

export function useInstallModule(workspaceId: string) {
  const queryClient = useQueryClient()

  return useMutation({
    mutationFn: (variables: { key: string; version?: string }) =>
      installWorkspaceModule(workspaceId, variables.key, variables.version),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: moduleKeys.all })
    },
  })
}

export function useUninstallModule(workspaceId: string) {
  const queryClient = useQueryClient()

  return useMutation({
    mutationFn: (moduleKey: string) => uninstallWorkspaceModule(workspaceId, moduleKey),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: moduleKeys.all })
    },
  })
}

interface UpdateModuleVariables extends AssistantModulePayload {
  key: string
}

export function useUpdateAssistantModule(workspaceId: string, assistantId: string) {
  const queryClient = useQueryClient()

  return useMutation({
    mutationFn: ({ key, enabled, settings }: UpdateModuleVariables) =>
      updateAssistantModule(workspaceId, assistantId, key, { enabled, settings }),
    onSuccess: (module) => {
      queryClient.setQueryData<AssistantModule[]>(
        moduleKeys.assistant(workspaceId, assistantId),
        (current) =>
          current ? current.map((item) => (item.key === module.key ? module : item)) : current,
      )
      void queryClient.invalidateQueries({
        queryKey: moduleKeys.assistant(workspaceId, assistantId),
      })
    },
  })
}
