import { mapWorkspaceRole } from '@/entities/workspace/mappers'
import type { InviteAcceptResult, InvitePreview } from './types'

export interface InvitePreviewDto {
  workspace_name: string
  email: string
  role: string
  expires_at: string
  status: string
}

export interface InviteAcceptDto {
  workspace_id?: string
  role?: string
}

export function mapInvitePreview(dto: InvitePreviewDto): InvitePreview {
  return {
    workspaceName: dto.workspace_name,
    email: dto.email,
    role: mapWorkspaceRole(dto.role),
    expiresAt: dto.expires_at,
    status: dto.status,
  }
}

export function mapInviteAccept(dto: InviteAcceptDto): InviteAcceptResult {
  return {
    workspaceId: dto.workspace_id ?? null,
    role: dto.role ? mapWorkspaceRole(dto.role) : null,
  }
}
