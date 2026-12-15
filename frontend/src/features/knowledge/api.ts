import { mapKnowledgeDocument, type KnowledgeDocumentDto } from '@/entities/document'
import type { KnowledgeDocument } from '@/entities/document'
import { endpoints } from '@/shared/api/endpoints'
import { request } from '@/shared/api/http-client'

import type {
  ExternalKnowledgeCheckPayload,
  ExternalKnowledgeCheckResult,
  ExternalKnowledgeSettings,
  ExternalKnowledgeSettingsDto,
  ExternalKnowledgeUpdatePayload,
} from './types'

export async function listDocuments(
  workspaceId: string,
  assistantId: string,
): Promise<KnowledgeDocument[]> {
  const data = await request<KnowledgeDocumentDto[]>(
    endpoints.documents.list(workspaceId, assistantId),
  )

  return data.map(mapKnowledgeDocument)
}

export async function uploadDocuments(
  workspaceId: string,
  assistantId: string,
  files: File[],
): Promise<void> {
  const formData = new FormData()
  for (const file of files) {
    formData.append('files', file)
  }

  await request<unknown>(endpoints.documents.list(workspaceId, assistantId), {
    method: 'POST',
    body: formData,
  })
}

export async function deleteDocument(
  workspaceId: string,
  assistantId: string,
  documentId: string,
): Promise<void> {
  await request<void>(endpoints.documents.byId(workspaceId, assistantId, documentId), {
    method: 'DELETE',
  })
}

export async function reindexDocument(
  workspaceId: string,
  assistantId: string,
  documentId: string,
): Promise<void> {
  await request<unknown>(endpoints.documents.reindex(workspaceId, assistantId, documentId), {
    method: 'POST',
  })
}

function mapExternalKnowledgeSettings(
  dto: ExternalKnowledgeSettingsDto,
): ExternalKnowledgeSettings {
  return {
    enabled: dto.enabled,
    url: dto.url,
    projectId: dto.project_id,
    apiKeyMasked: dto.api_key_masked,
  }
}

export async function getExternalKnowledgeSettings(
  workspaceId: string,
  assistantId: string,
): Promise<ExternalKnowledgeSettings> {
  const data = await request<ExternalKnowledgeSettingsDto>(
    endpoints.externalKnowledge.settings(workspaceId, assistantId),
  )

  return mapExternalKnowledgeSettings(data)
}

export async function updateExternalKnowledgeSettings(
  workspaceId: string,
  assistantId: string,
  payload: ExternalKnowledgeUpdatePayload,
): Promise<ExternalKnowledgeSettings> {
  const data = await request<ExternalKnowledgeSettingsDto>(
    endpoints.externalKnowledge.settings(workspaceId, assistantId),
    { method: 'PUT', body: payload },
  )

  return mapExternalKnowledgeSettings(data)
}

export async function checkExternalKnowledge(
  workspaceId: string,
  assistantId: string,
  payload: ExternalKnowledgeCheckPayload,
): Promise<ExternalKnowledgeCheckResult> {
  return request<ExternalKnowledgeCheckResult>(
    endpoints.externalKnowledge.check(workspaceId, assistantId),
    { method: 'POST', body: payload },
  )
}
