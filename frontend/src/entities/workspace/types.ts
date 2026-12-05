export type WorkspaceRole = 'owner' | 'admin' | 'editor'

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

export const workspaceRoleLabels: Record<WorkspaceRole, string> = {
  owner: 'Владелец',
  admin: 'Администратор',
  editor: 'Редактор',
}

export const workspaceRoleDescriptions: Record<WorkspaceRole, string> = {
  owner: 'Полный доступ к проекту, участникам и удалению',
  admin: 'Управляет ассистентами, базой знаний и приглашениями',
  editor: 'Загружает и удаляет документы базы знаний',
}
