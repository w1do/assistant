import type { WorkspaceRole } from '@/shared/lib/workspace-role'

export interface Workspace {
  id: string
  name: string
  slug: string
  role: WorkspaceRole
  createdAt: string
}

export type LlmEmbeddingProvider = 'openai' | 'ollama'

/** Эффективные значения LLM платформы без переопределений проекта. */
export interface WorkspaceLlmDefaults {
  chatBaseUrl: string
  chatModel: string
  embeddingProvider: LlmEmbeddingProvider
  embeddingBaseUrl: string
  embeddingModel: string
}

export interface WorkspaceDetails extends Workspace {
  llmApiKeyMasked: string | null
  llmChatBaseUrl: string | null
  llmChatModel: string | null
  llmChatApiKeyMasked: string | null
  llmEmbeddingProvider: LlmEmbeddingProvider | null
  llmEmbeddingBaseUrl: string | null
  llmEmbeddingModel: string | null
  llmEmbeddingApiKeyMasked: string | null
  llmDefaults: WorkspaceLlmDefaults
  embeddingIndexModel: string | null
  embeddingIndexDim: number | null
  embeddingReindexRequired: boolean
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
