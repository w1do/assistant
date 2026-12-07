import {
  mapScenario,
  mapScenarioActivation,
  mapScenarioDetail,
  toScenarioGraphDto,
  type ScenarioActivationDto,
  type ScenarioDetailDto,
  type ScenarioDto,
} from '@/entities/scenario'
import type {
  Scenario,
  ScenarioActivation,
  ScenarioDetail,
  ScenarioGraph,
} from '@/entities/scenario'
import { endpoints } from '@/shared/api/endpoints'
import { request } from '@/shared/api/http-client'

export async function listScenarios(workspaceId: string): Promise<Scenario[]> {
  const data = await request<ScenarioDto[]>(endpoints.scenarios.list(workspaceId))
  return data.map(mapScenario)
}

export async function fetchScenario(
  workspaceId: string,
  scenarioId: string,
): Promise<ScenarioDetail> {
  const data = await request<ScenarioDetailDto>(endpoints.scenarios.byId(workspaceId, scenarioId))
  return mapScenarioDetail(data)
}

export async function createScenario(workspaceId: string, name: string): Promise<ScenarioDetail> {
  const data = await request<ScenarioDetailDto>(endpoints.scenarios.list(workspaceId), {
    method: 'POST',
    body: { name },
  })
  return mapScenarioDetail(data)
}

export async function saveScenarioGraph(
  workspaceId: string,
  scenarioId: string,
  graph: ScenarioGraph,
): Promise<ScenarioDetail> {
  const data = await request<ScenarioDetailDto>(endpoints.scenarios.byId(workspaceId, scenarioId), {
    method: 'PATCH',
    body: { graph: toScenarioGraphDto(graph) },
  })
  return mapScenarioDetail(data)
}

export async function publishScenario(
  workspaceId: string,
  scenarioId: string,
): Promise<ScenarioDetail> {
  const data = await request<ScenarioDetailDto>(
    endpoints.scenarios.publish(workspaceId, scenarioId),
    { method: 'POST' },
  )
  return mapScenarioDetail(data)
}

export async function listAssistantScenarios(
  workspaceId: string,
  assistantId: string,
): Promise<ScenarioActivation[]> {
  const data = await request<ScenarioActivationDto[]>(
    endpoints.scenarios.assistantActivations(workspaceId, assistantId),
  )
  return data.map(mapScenarioActivation)
}

export async function activateAssistantScenario(
  workspaceId: string,
  assistantId: string,
  scenarioId: string,
): Promise<ScenarioActivation> {
  const data = await request<ScenarioActivationDto>(
    endpoints.scenarios.assistantActivation(workspaceId, assistantId, scenarioId),
    { method: 'POST' },
  )
  return mapScenarioActivation(data)
}

export async function setAssistantScenarioEnabled(
  workspaceId: string,
  assistantId: string,
  scenarioId: string,
  enabled: boolean,
): Promise<ScenarioActivation> {
  const data = await request<ScenarioActivationDto>(
    endpoints.scenarios.assistantActivation(workspaceId, assistantId, scenarioId),
    { method: 'PATCH', body: { is_enabled: enabled } },
  )
  return mapScenarioActivation(data)
}

export async function reorderAssistantScenarios(
  workspaceId: string,
  assistantId: string,
  scenarioIds: string[],
): Promise<ScenarioActivation[]> {
  const data = await request<ScenarioActivationDto[]>(
    endpoints.scenarios.assistantActivationOrder(workspaceId, assistantId),
    { method: 'PUT', body: { scenario_ids: scenarioIds } },
  )
  return data.map(mapScenarioActivation)
}
