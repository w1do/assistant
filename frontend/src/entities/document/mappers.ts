import type { DocumentStatus, KnowledgeDocument } from './types'

export interface KnowledgeDocumentDto {
  id: string
  assistant_id?: string
  workspace_id?: string
  filename: string
  content_type?: string
  ext: string
  size_bytes: number
  status: string
  progress: number
  error_message: string | null
  chunks_count: number
  created_at: string
}

const STATUSES: readonly DocumentStatus[] = ['uploaded', 'processing', 'ready', 'error']

export function mapDocumentStatus(value: string): DocumentStatus {
  return STATUSES.includes(value as DocumentStatus) ? (value as DocumentStatus) : 'error'
}

export function mapKnowledgeDocument(dto: KnowledgeDocumentDto): KnowledgeDocument {
  return {
    id: dto.id,
    filename: dto.filename,
    ext: dto.ext,
    sizeBytes: dto.size_bytes,
    status: mapDocumentStatus(dto.status),
    progress: dto.progress ?? 0,
    errorMessage: dto.error_message,
    chunksCount: dto.chunks_count ?? 0,
    createdAt: dto.created_at,
  }
}
