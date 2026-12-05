import {
  mapWorkspace,
  mapWorkspaceDetails,
  mapWorkspaceInvite,
  mapWorkspaceMember,
  type Workspace,
  type WorkspaceDetails,
  type WorkspaceDetailsDto,
  type WorkspaceDto,
  type WorkspaceInvite,
  type WorkspaceInviteDto,
  type WorkspaceMember,
  type WorkspaceMemberDto,
  type WorkspaceRole,
} from '@/entities/workspace'
import { endpoints } from '@/shared/api/endpoints'
import { request } from '@/shared/api/http-client'

export async function listWorkspaces(): Promise<Workspace[]> {
  const data = await request<WorkspaceDto[]>(endpoints.workspaces.list)
  return data.map(mapWorkspace)
}

export async function createWorkspace(name: string): Promise<Workspace> {
  const data = await request<WorkspaceDto>(endpoints.workspaces.list, {
    method: 'POST',
    body: { name },
  })

  return mapWorkspace(data)
}

export async function fetchWorkspace(workspaceId: string): Promise<WorkspaceDetails> {
  const data = await request<WorkspaceDetailsDto>(endpoints.workspaces.byId(workspaceId))
  return mapWorkspaceDetails(data)
}

export async function deleteWorkspace(workspaceId: string): Promise<void> {
  await request<void>(endpoints.workspaces.remove(workspaceId), { method: 'DELETE' })
}

export interface UpdateWorkspacePayload {
  name?: string
  llmApiKey?: string
}

export async function updateWorkspace(
  workspaceId: string,
  payload: UpdateWorkspacePayload,
): Promise<WorkspaceDetails> {
  const data = await request<WorkspaceDetailsDto>(endpoints.workspaces.byId(workspaceId), {
    method: 'PATCH',
    body: {
      ...(payload.name !== undefined ? { name: payload.name } : {}),
      ...(payload.llmApiKey ? { llm_api_key: payload.llmApiKey } : {}),
    },
  })

  return mapWorkspaceDetails(data)
}

export async function listWorkspaceMembers(workspaceId: string): Promise<WorkspaceMember[]> {
  const data = await request<WorkspaceMemberDto[]>(endpoints.workspaces.members(workspaceId))
  return data.map(mapWorkspaceMember)
}

export async function listWorkspaceInvites(workspaceId: string): Promise<WorkspaceInvite[]> {
  const data = await request<WorkspaceInviteDto[]>(endpoints.workspaces.invites(workspaceId))
  return data.map(mapWorkspaceInvite)
}

export interface CreateInvitePayload {
  email: string
  role: WorkspaceRole
}

export async function createWorkspaceInvite(
  workspaceId: string,
  payload: CreateInvitePayload,
): Promise<WorkspaceInvite> {
  const data = await request<WorkspaceInviteDto>(endpoints.workspaces.invites(workspaceId), {
    method: 'POST',
    body: payload,
  })

  return mapWorkspaceInvite(data)
}

export async function deleteWorkspaceInvite(workspaceId: string, inviteId: string): Promise<void> {
  await request<void>(endpoints.workspaces.inviteById(workspaceId, inviteId), {
    method: 'DELETE',
  })
}
