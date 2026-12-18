import type { WorkspaceRole } from '@/shared/lib/workspace-role'

export interface InvitePreview {
  workspaceName: string
  email: string
  role: WorkspaceRole
  expiresAt: string
  status: string
}

export interface InviteAcceptResult {
  workspaceId: string | null
  role: WorkspaceRole | null
}

export const inviteStatusLabels: Record<string, string> = {
  pending: 'Ожидает принятия',
  accepted: 'Приглашение уже принято',
  expired: 'Срок действия истёк',
  revoked: 'Приглашение отозвано',
}

export function inviteStatusLabel(status: string): string {
  return inviteStatusLabels[status] ?? 'Приглашение недоступно'
}

export function isInvitePending(status: string): boolean {
  return status === 'pending'
}
