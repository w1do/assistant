import {
  mapApiKey,
  mapApiKeyCreated,
  type ApiKeyDto,
  type ApiKeyCreatedDto,
} from '@/entities/api-key'
import type { ApiKey, ApiKeyCreated, ApiKeyScope } from '@/entities/api-key'
import { endpoints } from '@/shared/api/endpoints'
import { request } from '@/shared/api/http-client'

export async function listApiKeys(
  workspaceId: string,
  assistantId: string,
): Promise<ApiKey[]> {
  const data = await request<ApiKeyDto[]>(endpoints.apiKeys.list(workspaceId, assistantId))
  return data.map(mapApiKey)
}

export async function createApiKey(
  workspaceId: string,
  assistantId: string,
  scopes?: ApiKeyScope[],
): Promise<ApiKeyCreated> {
  const data = await request<ApiKeyCreatedDto>(endpoints.apiKeys.list(workspaceId, assistantId), {
    method: 'POST',
    ...(scopes ? { body: { scopes } } : {}),
  })

  return mapApiKeyCreated(data)
}

export async function rotateApiKey(
  workspaceId: string,
  assistantId: string,
  scopes?: ApiKeyScope[],
): Promise<ApiKeyCreated> {
  const data = await request<ApiKeyCreatedDto>(endpoints.apiKeys.rotate(workspaceId, assistantId), {
    method: 'POST',
    ...(scopes ? { body: { scopes } } : {}),
  })

  return mapApiKeyCreated(data)
}

export async function revokeApiKey(
  workspaceId: string,
  assistantId: string,
  keyId: string,
): Promise<ApiKey> {
  const data = await request<ApiKeyDto>(
    endpoints.apiKeys.revoke(workspaceId, assistantId, keyId),
    { method: 'POST' },
  )

  return mapApiKey(data)
}
