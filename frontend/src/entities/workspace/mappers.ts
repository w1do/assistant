import type {
  Workspace,
  WorkspaceDetails,
  WorkspaceInvite,
  WorkspaceMember,
  WorkspaceRole,
} from './types'

export interface WorkspaceDto {
  id: string
  name: string
  slug: string
  role: string
  created_at: string
}

export interface WorkspaceDetailsDto extends WorkspaceDto {
  llm_api_key_masked: string | null
  updated_at: string
}

export interface WorkspaceMemberDto {
  user_id: string
  email: string
  full_name: string
  role: string
  created_at: string
}

export interface WorkspaceInviteDto {
  id: string
  email: string
  role: string
  expires_at: string
  created_at: string
}

const WORKSPACE_ROLES: readonly WorkspaceRole[] = ['owner', 'admin', 'editor']

export function mapWorkspaceRole(role: string): WorkspaceRole {
  return WORKSPACE_ROLES.includes(role as WorkspaceRole) ? (role as WorkspaceRole) : 'editor'
}

export function mapWorkspace(dto: WorkspaceDto): Workspace {
  return {
    id: dto.id,
    name: dto.name,
    slug: dto.slug,
    role: mapWorkspaceRole(dto.role),
    createdAt: dto.created_at,
  }
}

export function mapWorkspaceDetails(dto: WorkspaceDetailsDto): WorkspaceDetails {
  return {
    ...mapWorkspace(dto),
    llmApiKeyMasked: dto.llm_api_key_masked,
    updatedAt: dto.updated_at,
  }
}

export function mapWorkspaceMember(dto: WorkspaceMemberDto): WorkspaceMember {
  return {
    userId: dto.user_id,
    email: dto.email,
    fullName: dto.full_name,
    role: mapWorkspaceRole(dto.role),
    createdAt: dto.created_at,
  }
}

export function mapWorkspaceInvite(dto: WorkspaceInviteDto): WorkspaceInvite {
  return {
    id: dto.id,
    email: dto.email,
    role: mapWorkspaceRole(dto.role),
    expiresAt: dto.expires_at,
    createdAt: dto.created_at,
  }
}
