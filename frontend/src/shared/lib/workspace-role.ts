export type WorkspaceRole = 'owner' | 'admin' | 'editor'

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

const WORKSPACE_ROLES: readonly WorkspaceRole[] = ['owner', 'admin', 'editor']

export function mapWorkspaceRole(role: string): WorkspaceRole {
  return WORKSPACE_ROLES.includes(role as WorkspaceRole) ? (role as WorkspaceRole) : 'editor'
}
