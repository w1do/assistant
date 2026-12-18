export const API_KEY_SCOPES = ['query', 'tasks', 'task_status', 'modules'] as const

export type ApiKeyScope = (typeof API_KEY_SCOPES)[number]

export interface ApiKey {
  id: string
  masked: string
  prefix: string
  last4: string
  scopes: ApiKeyScope[]
  isActive: boolean
  createdAt: string
  revokedAt: string | null
  lastUsedAt: string | null
}

/** Полное значение ключа: сервер отдаёт его только при создании и перевыпуске. */
export interface ApiKeyCreated extends ApiKey {
  key: string
}
