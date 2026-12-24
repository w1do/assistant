import type { components } from '@/shared/api/generated/schema'
import { mapWorkspaceRole } from '@/shared/lib/workspace-role'

import type {
  LlmEmbeddingProvider,
  Workspace,
  WorkspaceDetails,
  WorkspaceInvite,
  WorkspaceMember,
} from './types'

export interface WorkspaceDto {
  id: string
  name: string
  slug: string
  role: string
  created_at: string
}

export interface WorkspaceDetailsDto extends WorkspaceDto {
  llm_api_key_masked: string | null
  llm_chat_base_url?: string | null
  llm_chat_model?: string | null
  llm_chat_api_key_masked?: string | null
  llm_embedding_provider?: string | null
  llm_embedding_base_url?: string | null
  llm_embedding_model?: string | null
  llm_embedding_api_key_masked?: string | null
  llm_defaults: components['schemas']['LLMDefaultsRead']
  embedding_index_model?: string | null
  embedding_index_dim?: number | null
  embedding_reindex_required: boolean
  updated_at: string
}

export interface WorkspaceMemberDto {
  user_id: string
  email: string
  full_name: string
  role: string
  created_at: string
}

export interface WorkspaceInviteDto {
  id: string
  email: string
  role: string
  expires_at: string
  created_at: string
}

export function mapWorkspace(dto: WorkspaceDto): Workspace {
  return {
    id: dto.id,
    name: dto.name,
    slug: dto.slug,
    role: mapWorkspaceRole(dto.role),
    createdAt: dto.created_at,
  }
}

const EMBEDDING_PROVIDERS: readonly LlmEmbeddingProvider[] = ['openai', 'ollama']

export function mapEmbeddingProvider(value: string): LlmEmbeddingProvider {
  return EMBEDDING_PROVIDERS.includes(value as LlmEmbeddingProvider)
    ? (value as LlmEmbeddingProvider)
    : 'openai'
}

export function mapWorkspaceDetails(dto: WorkspaceDetailsDto): WorkspaceDetails {
  return {
    ...mapWorkspace(dto),
    llmApiKeyMasked: dto.llm_api_key_masked,
    llmChatBaseUrl: dto.llm_chat_base_url ?? null,
    llmChatModel: dto.llm_chat_model ?? null,
    llmChatApiKeyMasked: dto.llm_chat_api_key_masked ?? null,
    llmEmbeddingProvider: dto.llm_embedding_provider
      ? mapEmbeddingProvider(dto.llm_embedding_provider)
      : null,
    llmEmbeddingBaseUrl: dto.llm_embedding_base_url ?? null,
    llmEmbeddingModel: dto.llm_embedding_model ?? null,
    llmEmbeddingApiKeyMasked: dto.llm_embedding_api_key_masked ?? null,
    llmDefaults: {
      chatBaseUrl: dto.llm_defaults.chat_base_url,
      chatModel: dto.llm_defaults.chat_model,
      embeddingProvider: mapEmbeddingProvider(dto.llm_defaults.embedding_provider),
      embeddingBaseUrl: dto.llm_defaults.embedding_base_url,
      embeddingModel: dto.llm_defaults.embedding_model,
    },
    embeddingIndexModel: dto.embedding_index_model ?? null,
    embeddingIndexDim: dto.embedding_index_dim ?? null,
    embeddingReindexRequired: dto.embedding_reindex_required,
    updatedAt: dto.updated_at,
  }
}

export function mapWorkspaceMember(dto: WorkspaceMemberDto): WorkspaceMember {
  return {
    userId: dto.user_id,
    email: dto.email,
    fullName: dto.full_name,
    role: mapWorkspaceRole(dto.role),
    createdAt: dto.created_at,
  }
}

export function mapWorkspaceInvite(dto: WorkspaceInviteDto): WorkspaceInvite {
  return {
    id: dto.id,
    email: dto.email,
    role: mapWorkspaceRole(dto.role),
    expiresAt: dto.expires_at,
    createdAt: dto.created_at,
  }
}
