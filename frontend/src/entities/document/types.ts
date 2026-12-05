export type DocumentStatus = 'uploaded' | 'processing' | 'ready' | 'error'

export interface KnowledgeDocument {
  id: string
  filename: string
  ext: string
  sizeBytes: number
  status: DocumentStatus
  progress: number
  errorMessage: string | null
  chunksCount: number
  createdAt: string
}

export const documentStatusLabels: Record<DocumentStatus, string> = {
  uploaded: 'В очереди',
  processing: 'Обработка',
  ready: 'Готов',
  error: 'Ошибка',
}

export function hasPendingDocuments(documents: KnowledgeDocument[] | undefined): boolean {
  return Boolean(
    documents?.some(
      (document) => document.status === 'uploaded' || document.status === 'processing',
    ),
  )
}
