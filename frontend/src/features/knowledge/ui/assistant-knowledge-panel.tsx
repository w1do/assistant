import { Database, FileText } from 'lucide-react'

import { documentStatusLabels } from '@/entities/document'
import { Badge } from '@/shared/ui/badge'

import { useDocuments } from '../hooks'
import { MAX_DOCUMENTS } from '../lib/validate-files'
import { DocumentList } from './document-list'
import { DocumentUploader } from './document-uploader'
import { ExternalKnowledgeSection } from './external-knowledge-section'

interface AssistantKnowledgePanelProps {
  workspaceId: string
  assistantId: string
  canManage: boolean
  canManageExternalKnowledge: boolean
}

export function AssistantKnowledgePanel({
  workspaceId,
  assistantId,
  canManage,
  canManageExternalKnowledge,
}: AssistantKnowledgePanelProps) {
  const documentsQuery = useDocuments(workspaceId, assistantId)
  const documents = documentsQuery.data ?? []
  const readyCount = documents.filter((document) => document.status === 'ready').length
  const errorCount = documents.filter((document) => document.status === 'error').length

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2 text-sm text-muted-foreground">
          <span className="flex size-8 items-center justify-center rounded-xl border border-white/10 bg-white/[0.04] text-primary">
            <Database className="size-4" aria-hidden />
          </span>
          <span>
            <span className="font-medium text-foreground">
              {documents.length} / {MAX_DOCUMENTS}
            </span>{' '}
            документов
          </span>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Badge
            variant="outline"
            className="rounded-full border-success/30 bg-success/10 text-success"
          >
            <FileText className="size-3" aria-hidden />
            {documentStatusLabels.ready}: {readyCount}
          </Badge>
          {errorCount > 0 ? (
            <Badge
              variant="outline"
              className="rounded-full border-destructive/30 bg-destructive/10 text-destructive"
            >
              {documentStatusLabels.error}: {errorCount}
            </Badge>
          ) : null}
          {documentsQuery.isFetching ? (
            <span className="text-xs text-muted-foreground">Обновляем…</span>
          ) : null}
        </div>
      </div>

      <DocumentUploader
        workspaceId={workspaceId}
        assistantId={assistantId}
        existingCount={documents.length}
        canManage={canManage}
      />

      <DocumentList
        workspaceId={workspaceId}
        assistantId={assistantId}
        documents={documents}
        isPending={documentsQuery.isPending}
        isError={documentsQuery.isError}
        error={documentsQuery.error}
        isFetching={documentsQuery.isFetching}
        onRetry={() => void documentsQuery.refetch()}
        canManage={canManage}
      />

      <ExternalKnowledgeSection
        workspaceId={workspaceId}
        assistantId={assistantId}
        canManage={canManageExternalKnowledge}
      />
    </div>
  )
}
