import {
  mapAssistantModule,
  mapWorkspaceModule,
  type AssistantModule,
  type AssistantModuleDto,
  type WorkspaceModule,
  type WorkspaceModuleDto,
} from '@/entities/module'
import { endpoints } from '@/shared/api/endpoints'
import { request } from '@/shared/api/http-client'

export async function listWorkspaceModules(workspaceId: string): Promise<WorkspaceModule[]> {
  const data = await request<WorkspaceModuleDto[]>(endpoints.modules.catalog(workspaceId))
  return data.map(mapWorkspaceModule)
}

export async function installWorkspaceModule(
  workspaceId: string,
  moduleKey: string,
  version?: string,
): Promise<WorkspaceModule> {
  const data = await request<WorkspaceModuleDto>(
    endpoints.modules.install(workspaceId, moduleKey),
    {
      method: 'POST',
      body: version ? { version } : {},
    },
  )

  return mapWorkspaceModule(data)
}

export async function uninstallWorkspaceModule(
  workspaceId: string,
  moduleKey: string,
): Promise<WorkspaceModule> {
  const data = await request<WorkspaceModuleDto>(
    endpoints.modules.module(workspaceId, moduleKey),
    {
      method: 'DELETE',
    },
  )

  return mapWorkspaceModule(data)
}

export async function listAssistantModules(
  workspaceId: string,
  assistantId: string,
): Promise<AssistantModule[]> {
  const data = await request<AssistantModuleDto[]>(
    endpoints.modules.assistantModules(workspaceId, assistantId),
  )

  return data.map(mapAssistantModule)
}

export interface AssistantModulePayload {
  enabled: boolean
  settings?: Record<string, unknown>
}

export async function updateAssistantModule(
  workspaceId: string,
  assistantId: string,
  moduleKey: string,
  payload: AssistantModulePayload,
): Promise<AssistantModule> {
  const data = await request<AssistantModuleDto>(
    endpoints.modules.assistantModule(workspaceId, assistantId, moduleKey),
    { method: 'PUT', body: payload },
  )

  return mapAssistantModule(data)
}
