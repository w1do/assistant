import { API_KEY_SCOPES, type ApiKey, type ApiKeyCreated, type ApiKeyScope } from './types'

export interface ApiKeyDto {
  id: string
  masked: string
  prefix: string
  last4: string
  scopes: string[]
  is_active: boolean
  created_at: string
  revoked_at: string | null
  last_used_at: string | null
}

export interface ApiKeyCreatedDto extends ApiKeyDto {
  key: string
}

function isApiKeyScope(value: string): value is ApiKeyScope {
  return (API_KEY_SCOPES as readonly string[]).includes(value)
}

export function mapApiKey(dto: ApiKeyDto): ApiKey {
  return {
    id: dto.id,
    masked: dto.masked,
    prefix: dto.prefix,
    last4: dto.last4,
    scopes: dto.scopes.filter(isApiKeyScope),
    isActive: Boolean(dto.is_active),
    createdAt: dto.created_at,
    revokedAt: dto.revoked_at,
    lastUsedAt: dto.last_used_at,
  }
}

export function mapApiKeyCreated(dto: ApiKeyCreatedDto): ApiKeyCreated {
  return { ...mapApiKey(dto), key: dto.key }
}
