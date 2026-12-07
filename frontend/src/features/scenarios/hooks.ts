import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import type { ScenarioActivation, ScenarioDetail, ScenarioGraph } from '@/entities/scenario'

import {
  activateAssistantScenario,
  applyScenario,
  createScenario,
  deleteScenario,
  fetchScenario,
  generateScenario,
  listAssistantScenarios,
  listScenarioTemplates,
  listScenarios,
  publishScenario,
  reorderAssistantScenarios,
  saveScenarioGraph,
  setAssistantScenarioEnabled,
  updateScenarioTriggers,
} from './api'

export const scenarioKeys = {
  all: ['scenarios'] as const,
  list: (workspaceId: string) => [...scenarioKeys.all, 'list', workspaceId] as const,
  templates: (workspaceId: string) => [...scenarioKeys.all, 'templates', workspaceId] as const,
  detail: (workspaceId: string, scenarioId: string) =>
    [...scenarioKeys.all, 'detail', workspaceId, scenarioId] as const,
  activations: (workspaceId: string, assistantId: string) =>
    [...scenarioKeys.all, 'activations', workspaceId, assistantId] as const,
  allActivations: () => [...scenarioKeys.all, 'activations'] as const,
}

export function useScenarios(workspaceId: string) {
  return useQuery({
    queryKey: scenarioKeys.list(workspaceId),
    queryFn: () => listScenarios(workspaceId),
  })
}

export function useScenarioTemplates(workspaceId: string) {
  return useQuery({
    queryKey: scenarioKeys.templates(workspaceId),
    queryFn: () => listScenarioTemplates(workspaceId),
    staleTime: 5 * 60 * 1000,
  })
}

export function useGenerateScenario(workspaceId: string) {
  const queryClient = useQueryClient()

  return useMutation({
    mutationFn: (prompt: string) => generateScenario(workspaceId, prompt),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: scenarioKeys.list(workspaceId) })
    },
  })
}

export function useScenario(workspaceId: string | undefined, scenarioId: string | undefined) {
  return useQuery({
    queryKey: scenarioKeys.detail(workspaceId ?? '', scenarioId ?? ''),
    queryFn: () => fetchScenario(workspaceId as string, scenarioId as string),
    enabled: Boolean(workspaceId && scenarioId),
  })
}

export function useCreateScenario(workspaceId: string) {
  const queryClient = useQueryClient()

  return useMutation({
    mutationFn: ({ name, triggers }: { name: string; triggers: readonly string[] }) =>
      createScenario(workspaceId, name, triggers),
    onSuccess: (detail) => {
      queryClient.setQueryData(scenarioKeys.detail(workspaceId, detail.id), detail)
      void queryClient.invalidateQueries({ queryKey: scenarioKeys.list(workspaceId) })
    },
  })
}

export function useSaveScenarioGraph(workspaceId: string, scenarioId: string) {
  const queryClient = useQueryClient()

  return useMutation({
    mutationFn: (graph: ScenarioGraph) => saveScenarioGraph(workspaceId, scenarioId, graph),
    onSuccess: (detail: ScenarioDetail) => {
      queryClient.setQueryData(scenarioKeys.detail(workspaceId, scenarioId), detail)
      void queryClient.invalidateQueries({ queryKey: scenarioKeys.list(workspaceId) })
    },
  })
}

export function useUpdateScenarioTriggers(workspaceId: string, scenarioId: string) {
  const queryClient = useQueryClient()

  return useMutation({
    mutationFn: (triggers: string[]) => updateScenarioTriggers(workspaceId, scenarioId, triggers),
    onSuccess: (detail: ScenarioDetail) => {
      queryClient.setQueryData(scenarioKeys.detail(workspaceId, scenarioId), detail)
      void queryClient.invalidateQueries({ queryKey: scenarioKeys.list(workspaceId) })
    },
  })
}

export function useDeleteScenario(workspaceId: string) {
  const queryClient = useQueryClient()

  return useMutation({
    mutationFn: (scenarioId: string) => deleteScenario(workspaceId, scenarioId),
    onSuccess: (_data, scenarioId) => {
      queryClient.removeQueries({ queryKey: scenarioKeys.detail(workspaceId, scenarioId) })
      void queryClient.invalidateQueries({ queryKey: scenarioKeys.list(workspaceId) })
      void queryClient.invalidateQueries({ queryKey: scenarioKeys.allActivations() })
    },
  })
}

export function usePublishScenario(workspaceId: string, scenarioId: string) {
  const queryClient = useQueryClient()

  return useMutation({
    mutationFn: () => publishScenario(workspaceId, scenarioId),
    onSuccess: (detail: ScenarioDetail) => {
      queryClient.setQueryData(scenarioKeys.detail(workspaceId, scenarioId), detail)
      void queryClient.invalidateQueries({ queryKey: scenarioKeys.list(workspaceId) })
      void queryClient.invalidateQueries({ queryKey: scenarioKeys.allActivations() })
    },
    onError: () => {
      // Сервер вернул ошибки валидатора — перечитываем сценарий, чтобы показать их на холсте.
      void queryClient.invalidateQueries({
        queryKey: scenarioKeys.detail(workspaceId, scenarioId),
      })
    },
  })
}

export function useApplyScenario(workspaceId: string, scenarioId: string) {
  const queryClient = useQueryClient()

  return useMutation({
    mutationFn: (assistantId: string) => applyScenario(workspaceId, scenarioId, assistantId),
    onSuccess: (result) => {
      queryClient.setQueryData(scenarioKeys.detail(workspaceId, scenarioId), result.scenario)
      void queryClient.invalidateQueries({ queryKey: scenarioKeys.list(workspaceId) })
      void queryClient.invalidateQueries({ queryKey: scenarioKeys.allActivations() })
    },
  })
}

export function useAssistantScenarios(workspaceId: string, assistantId: string) {
  return useQuery({
    queryKey: scenarioKeys.activations(workspaceId, assistantId),
    queryFn: () => listAssistantScenarios(workspaceId, assistantId),
  })
}

export function useActivateScenario(workspaceId: string, assistantId: string) {
  const queryClient = useQueryClient()

  return useMutation({
    mutationFn: (scenarioId: string) =>
      activateAssistantScenario(workspaceId, assistantId, scenarioId),
    onSuccess: (activation) => {
      const key = scenarioKeys.activations(workspaceId, assistantId)
      queryClient.setQueryData<ScenarioActivation[]>(key, (previous) =>
        previous ? [...previous, activation] : [activation],
      )
      void queryClient.invalidateQueries({ queryKey: key })
    },
  })
}

interface ToggleActivationVariables {
  scenarioId: string
  enabled: boolean
}

export function useSetScenarioEnabled(workspaceId: string, assistantId: string) {
  const queryClient = useQueryClient()

  return useMutation({
    mutationFn: ({ scenarioId, enabled }: ToggleActivationVariables) =>
      setAssistantScenarioEnabled(workspaceId, assistantId, scenarioId, enabled),
    onMutate: async ({ scenarioId, enabled }) => {
      const key = scenarioKeys.activations(workspaceId, assistantId)
      await queryClient.cancelQueries({ queryKey: key })
      const previous = queryClient.getQueryData<ScenarioActivation[]>(key)

      if (previous) {
        queryClient.setQueryData<ScenarioActivation[]>(
          key,
          previous.map((activation) =>
            activation.scenarioId === scenarioId
              ? { ...activation, isEnabled: enabled }
              : activation,
          ),
        )
      }

      return { previous }
    },
    onError: (_error, _variables, context) => {
      if (context?.previous) {
        queryClient.setQueryData(
          scenarioKeys.activations(workspaceId, assistantId),
          context.previous,
        )
      }
    },
    onSettled: () => {
      void queryClient.invalidateQueries({
        queryKey: scenarioKeys.activations(workspaceId, assistantId),
      })
    },
  })
}

export function useReorderScenarios(workspaceId: string, assistantId: string) {
  const queryClient = useQueryClient()

  return useMutation({
    mutationFn: (scenarioIds: string[]) =>
      reorderAssistantScenarios(workspaceId, assistantId, scenarioIds),
    onSuccess: (activations) => {
      queryClient.setQueryData(scenarioKeys.activations(workspaceId, assistantId), activations)
    },
  })
}
