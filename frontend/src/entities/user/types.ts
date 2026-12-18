import type { WorkspaceRole } from '@/shared/lib/workspace-role'

export interface User {
  id: string
  email: string
  fullName: string
  isSuperadmin: boolean
  isEmailConfirmed?: boolean
}

export interface Membership {
  workspaceId: string
  workspaceName: string
  role: WorkspaceRole
}

export interface CurrentUser extends User {
  memberships: Membership[]
}
