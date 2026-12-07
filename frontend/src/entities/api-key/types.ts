export interface ApiKey {
  id: string
  masked: string
  prefix: string
  last4: string
  isActive: boolean
  createdAt: string
  revokedAt: string | null
  lastUsedAt: string | null
}

/** Полное значение ключа: сервер отдаёт его только при создании и перевыпуске. */
export interface ApiKeyCreated extends ApiKey {
  key: string
}
