export type ExternalKnowledgeCheckStatus =
  | 'ok'
  | 'unauthorized'
  | 'not_found'
  | 'invalid_url'
  | 'unavailable'
  | 'timeout'
  | 'not_configured'
  | 'error'

export interface ExternalKnowledgeSettings {
  enabled: boolean
  url: string | null
  projectId: string | null
  apiKeyMasked: string | null
}

export interface ExternalKnowledgeSettingsDto {
  enabled: boolean
  url: string | null
  project_id: string | null
  api_key_masked: string | null
}

export interface ExternalKnowledgeUpdatePayload {
  enabled: boolean
  url: string | null
  project_id: string | null
  api_key?: string
  clear_api_key?: boolean
}

export interface ExternalKnowledgeCheckPayload {
  url?: string | null
  project_id?: string | null
  api_key?: string
}

export interface ExternalKnowledgeCheckResult {
  ok: boolean
  status: ExternalKnowledgeCheckStatus
  message: string
}
