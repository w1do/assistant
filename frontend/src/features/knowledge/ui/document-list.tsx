import { FileText, Loader2, RefreshCw, RotateCcw, Trash2, TriangleAlert } from 'lucide-react'
import { useState } from 'react'
import { toast } from 'sonner'

import {
  documentStatusLabels,
  type DocumentStatus,
  type KnowledgeDocument,
} from '@/entities/document'
import { getErrorMessage } from '@/shared/api/errors'
import { cn } from '@/shared/lib/cn'
import { formatBytes, formatDate, pluralize } from '@/shared/lib/format'
import { Badge } from '@/shared/ui/badge'
import { Button } from '@/shared/ui/button'
import { ConfirmDialog } from '@/shared/ui/confirm-dialog'
import { EmptyState } from '@/shared/ui/empty-state'
import { Skeleton } from '@/shared/ui/skeleton'

import { useDeleteDocument, useReindexDocument } from '../hooks'

const STATUS_STYLES: Record<DocumentStatus, string> = {
  uploaded: 'border-white/12 bg-white/[0.05] text-muted-foreground',
  processing: 'border-sky-400/30 bg-sky-400/10 text-sky-200',
  ready: 'border-success/35 bg-success/10 text-success',
  error: 'border-destructive/35 bg-destructive/10 text-destructive',
}

interface DocumentListProps {
  workspaceId: string
  assistantId: string
  documents: KnowledgeDocument[]
  isPending: boolean
  isError: boolean
  error: unknown
  isFetching: boolean
  onRetry: () => void
  canManage: boolean
}

export function DocumentList({
  workspaceId,
  assistantId,
  documents,
  isPending,
  isError,
  error,
  isFetching,
  onRetry,
  canManage,
}: DocumentListProps) {
  const deleteDocument = useDeleteDocument(workspaceId, assistantId)
  const reindexDocument = useReindexDocument(workspaceId, assistantId)
  const [deleteTarget, setDeleteTarget] = useState<KnowledgeDocument | null>(null)

  const confirmDelete = async () => {
    if (!deleteTarget) return

    try {
      await deleteDocument.mutateAsync(deleteTarget.id)
      toast.success('Документ удалён', { description: deleteTarget.filename })
      setDeleteTarget(null)
    } catch (deleteError) {
      toast.error('Не удалось удалить документ', {
        description: getErrorMessage(deleteError),
      })
    }
  }

  const handleReindex = async (document: KnowledgeDocument) => {
    try {
      await reindexDocument.mutateAsync(document.id)
      toast.success('Документ отправлен на переиндексацию', {
        description: document.filename,
      })
    } catch (reindexError) {
      toast.error('Не удалось запустить переиндексацию', {
        description: getErrorMessage(reindexError),
      })
    }
  }

  if (isPending) {
    return (
      <div className="space-y-2" aria-busy="true">
        {Array.from({ length: 3 }).map((_, index) => (
          <div key={index} className="flex items-center gap-3 rounded-2xl px-3 py-3">
            <Skeleton className="size-9 rounded-xl" />
            <div className="flex-1 space-y-2">
              <Skeleton className="h-3.5 w-48" />
              <Skeleton className="h-3 w-28" />
            </div>
            <Skeleton className="h-5 w-24 rounded-full" />
          </div>
        ))}
      </div>
    )
  }

  if (isError) {
    return (
      <EmptyState
        compact
        icon={TriangleAlert}
        title="Не удалось загрузить документы"
        description={getErrorMessage(error)}
        action={
          <Button size="sm" variant="outline" onClick={onRetry} disabled={isFetching}>
            <RefreshCw className={isFetching ? 'animate-spin' : undefined} />
            Повторить
          </Button>
        }
      />
    )
  }

  if (documents.length === 0) {
    return (
      <EmptyState
        compact
        icon={FileText}
        title="База знаний пуста"
        description="Загрузите PDF, DOCX, TXT, MD, CSV или HTML — ассистент будет отвечать по этим документам."
      />
    )
  }

  return (
    <>
      <ul className="divide-y divide-white/[0.06]">
        {documents.map((document) => {
          const isDeleting = deleteDocument.isPending && deleteDocument.variables === document.id
          const isReindexing =
            reindexDocument.isPending && reindexDocument.variables === document.id
          const showProgress = document.status === 'processing' || document.status === 'uploaded'

          return (
            <li key={document.id} className="flex items-start gap-3 px-1 py-3">
              <span className="mt-0.5 flex size-9 shrink-0 items-center justify-center rounded-xl border border-white/10 bg-white/[0.04] text-muted-foreground">
                <FileText className="size-4" aria-hidden />
              </span>

              <div className="min-w-0 flex-1">
                <div className="flex flex-wrap items-center gap-2">
                  <p className="truncate text-sm font-medium text-foreground">
                    {document.filename}
                  </p>
                  <Badge
                    variant="outline"
                    className={cn(
                      'rounded-full border px-2 py-0 text-[10px]',
                      STATUS_STYLES[document.status],
                    )}
                  >
                    {documentStatusLabels[document.status]}
                  </Badge>
                </div>

                <div className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-muted-foreground">
                  <span>{formatBytes(document.sizeBytes)}</span>
                  <span>{formatDate(document.createdAt)}</span>
                  {document.status === 'ready' ? (
                    <span>
                      {document.chunksCount}{' '}
                      {pluralize(document.chunksCount, 'чанк', 'чанка', 'чанков')}
                    </span>
                  ) : null}
                </div>

                {showProgress ? (
                  <div className="mt-2 space-y-1">
                    <div
                      role="progressbar"
                      aria-label={`Индексация ${document.filename}`}
                      aria-valuemin={0}
                      aria-valuemax={100}
                      aria-valuenow={Math.round(document.progress)}
                      className="h-1.5 overflow-hidden rounded-full bg-white/[0.06]"
                    >
                      <div
                        className="h-full rounded-full bg-primary transition-[width] duration-500"
                        style={{ width: `${Math.min(Math.max(document.progress, 0), 100)}%` }}
                      />
                    </div>
                    <p className="text-[11px] text-muted-foreground">
                      {document.status === 'uploaded'
                        ? 'Ожидает обработки'
                        : `Индексация · ${Math.round(document.progress)}%`}
                    </p>
                  </div>
                ) : null}

                {document.status === 'error' && document.errorMessage ? (
                  <p className="mt-1.5 text-xs text-destructive">{document.errorMessage}</p>
                ) : null}
              </div>

              {canManage ? (
                <div className="flex shrink-0 items-center gap-1">
                  {document.status === 'ready' || document.status === 'error' ? (
                    <Button
                      type="button"
                      variant="ghost"
                      size="icon-sm"
                      disabled={isReindexing}
                      onClick={() => void handleReindex(document)}
                      aria-label={`Переиндексировать ${document.filename}`}
                    >
                      {isReindexing ? (
                        <Loader2 className="animate-spin" />
                      ) : (
                        <RotateCcw className="size-4" />
                      )}
                    </Button>
                  ) : null}
                  <Button
                    type="button"
                    variant="ghost"
                    size="icon-sm"
                    className="text-muted-foreground hover:text-destructive"
                    disabled={isDeleting}
                    onClick={() => setDeleteTarget(document)}
                    aria-label={`Удалить ${document.filename}`}
                  >
                    {isDeleting ? (
                      <Loader2 className="animate-spin" />
                    ) : (
                      <Trash2 className="size-4" />
                    )}
                  </Button>
                </div>
              ) : null}
            </li>
          )
        })}
      </ul>

      <ConfirmDialog
        open={Boolean(deleteTarget)}
        onOpenChange={(open) => !open && setDeleteTarget(null)}
        title="Удалить документ?"
        description={
          <>
            Файл <span className="font-medium text-foreground">{deleteTarget?.filename}</span> и все
            его чанки будут удалены из базы знаний ассистента.
          </>
        }
        confirmLabel="Удалить"
        destructive
        pending={deleteDocument.isPending}
        onConfirm={() => void confirmDelete()}
      />
    </>
  )
}
