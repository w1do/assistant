import {
  mapScenario,
  mapScenarioActivation,
  mapScenarioApplyResult,
  mapScenarioDetail,
  mapScenarioGeneratedDraft,
  mapScenarioTemplate,
  normalizeScenarioTriggers,
  toScenarioGraphDto,
  type ScenarioActivationDto,
  type ScenarioApplyResultDto,
  type ScenarioDetailDto,
  type ScenarioDto,
  type ScenarioGeneratedDraftDto,
  type ScenarioTemplateDto,
} from '@/entities/scenario'
import type {
  Scenario,
  ScenarioActivation,
  ScenarioApplyResult,
  ScenarioDetail,
  ScenarioGeneratedDraft,
  ScenarioGraph,
  ScenarioTemplate,
} from '@/entities/scenario'
import { endpoints } from '@/shared/api/endpoints'
import { request } from '@/shared/api/http-client'

export async function listScenarios(workspaceId: string): Promise<Scenario[]> {
  const data = await request<ScenarioDto[]>(endpoints.scenarios.list(workspaceId))
  return data.map(mapScenario)
}

export async function listScenarioTemplates(workspaceId: string): Promise<ScenarioTemplate[]> {
  const data = await request<ScenarioTemplateDto[]>(endpoints.scenarios.templates(workspaceId))
  return data.map(mapScenarioTemplate)
}

export async function generateScenario(
  workspaceId: string,
  prompt: string,
): Promise<ScenarioGeneratedDraft> {
  const data = await request<ScenarioGeneratedDraftDto>(endpoints.scenarios.generate(workspaceId), {
    method: 'POST',
    body: { prompt },
  })
  return mapScenarioGeneratedDraft(data)
}

export async function fetchScenario(
  workspaceId: string,
  scenarioId: string,
): Promise<ScenarioDetail> {
  const data = await request<ScenarioDetailDto>(endpoints.scenarios.byId(workspaceId, scenarioId))
  return mapScenarioDetail(data)
}

export async function createScenario(
  workspaceId: string,
  name: string,
  triggers: readonly string[] = [],
): Promise<ScenarioDetail> {
  const data = await request<ScenarioDetailDto>(endpoints.scenarios.list(workspaceId), {
    method: 'POST',
    body: { name, triggers: normalizeScenarioTriggers(triggers) },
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

export async function updateScenarioTriggers(
  workspaceId: string,
  scenarioId: string,
  triggers: readonly string[],
): Promise<ScenarioDetail> {
  const data = await request<ScenarioDetailDto>(endpoints.scenarios.byId(workspaceId, scenarioId), {
    method: 'PATCH',
    body: { triggers: normalizeScenarioTriggers(triggers) },
  })
  return mapScenarioDetail(data)
}

export async function deleteScenario(workspaceId: string, scenarioId: string): Promise<void> {
  await request<void>(endpoints.scenarios.byId(workspaceId, scenarioId), { method: 'DELETE' })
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

export async function applyScenario(
  workspaceId: string,
  scenarioId: string,
  assistantId: string,
): Promise<ScenarioApplyResult> {
  const data = await request<ScenarioApplyResultDto>(
    endpoints.scenarios.apply(workspaceId, scenarioId),
    { method: 'POST', body: { assistant_id: assistantId } },
  )
  return mapScenarioApplyResult(data)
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
