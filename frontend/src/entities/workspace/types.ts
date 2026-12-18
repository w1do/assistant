import type { WorkspaceRole } from '@/shared/lib/workspace-role'

export interface Workspace {
  id: string
  name: string
  slug: string
  role: WorkspaceRole
  createdAt: string
}

export interface WorkspaceDetails extends Workspace {
  llmApiKeyMasked: string | null
  updatedAt: string
}

export interface WorkspaceMember {
  userId: string
  email: string
  fullName: string
  role: WorkspaceRole
  createdAt: string
}

export interface WorkspaceInvite {
  id: string
  email: string
  role: WorkspaceRole
  expiresAt: string
  createdAt: string
}
