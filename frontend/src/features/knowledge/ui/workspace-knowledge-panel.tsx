import { ArrowRight, BookOpen, FileText, RefreshCw, TriangleAlert } from 'lucide-react'
import { Link } from 'react-router-dom'

import { useAssistants } from '@/features/assistants/hooks'
import { getErrorMessage } from '@/shared/api/errors'
import { AssistantAvatar } from '@/features/assistants/ui/assistant-avatar'
import { Button } from '@/shared/ui/button'
import { EmptyState } from '@/shared/ui/empty-state'
import { GlassCard } from '@/shared/ui/glass-card'
import { Skeleton } from '@/shared/ui/skeleton'
import { pluralize } from '@/shared/lib/format'

export function WorkspaceKnowledgePanel({ workspaceId }: { workspaceId: string }) {
  const assistantsQuery = useAssistants(workspaceId)
  const knownCounts =
    assistantsQuery.data
      ?.map((assistant) => assistant.documentsCount)
      .filter((count): count is number => count !== null) ?? []
  const totalDocuments =
    knownCounts.length > 0 ? knownCounts.reduce((total, count) => total + count, 0) : null

  if (assistantsQuery.isPending) {
    return (
      <div className="grid gap-3 sm:grid-cols-2" aria-busy="true">
        {Array.from({ length: 2 }).map((_, index) => (
          <div key={index} className="glass-subtle flex items-center gap-3 rounded-2xl p-4">
            <Skeleton className="size-10 rounded-xl" />
            <div className="flex-1 space-y-2">
              <Skeleton className="h-3.5 w-32" />
              <Skeleton className="h-3 w-20" />
            </div>
          </div>
        ))}
      </div>
    )
  }

  if (assistantsQuery.isError) {
    return (
      <EmptyState
        icon={TriangleAlert}
        title="Не удалось загрузить базу знаний"
        description={getErrorMessage(assistantsQuery.error)}
        action={
          <Button
            variant="outline"
            onClick={() => void assistantsQuery.refetch()}
            disabled={assistantsQuery.isFetching}
          >
            <RefreshCw className={assistantsQuery.isFetching ? 'animate-spin' : undefined} />
            Повторить
          </Button>
        }
      />
    )
  }

  if (!assistantsQuery.data || assistantsQuery.data.length === 0) {
    return (
      <EmptyState
        icon={BookOpen}
        title="Базы знаний пока нет"
        description="Создайте ассистента и загрузите документы — здесь появится сводка по всем ботам проекта."
        action={
          <Button asChild>
            <Link to={`/workspaces/${workspaceId}?tab=assistants`}>
              К ассистентам
              <ArrowRight />
            </Link>
          </Button>
        }
      />
    )
  }

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h2 className="flex items-center gap-2 text-lg font-semibold text-foreground">
            <BookOpen className="size-5 text-primary" aria-hidden />
            База знаний проекта
          </h2>
          <p className="mt-1 text-sm text-muted-foreground">
            {totalDocuments !== null ? (
              <>
                Всего документов: <span className="text-foreground">{totalDocuments}</span>.{' '}
              </>
            ) : null}
            Откройте ассистента, чтобы загрузить файлы и следить за индексацией.
          </p>
        </div>
      </div>

      <div className="grid gap-3 sm:grid-cols-2">
        {assistantsQuery.data.map((assistant) => (
          <GlassCard key={assistant.id} interactive className="flex items-center gap-3 p-4">
            <AssistantAvatar assistant={assistant} className="size-10" />

            <div className="min-w-0 flex-1">
              <p className="truncate text-sm font-medium text-foreground">{assistant.name}</p>
              <p className="mt-0.5 flex items-center gap-1.5 text-xs text-muted-foreground">
                <FileText className="size-3.5" aria-hidden />
                {assistant.documentsCount !== null
                  ? `${assistant.documentsCount} ${pluralize(
                      assistant.documentsCount,
                      'документ',
                      'документа',
                      'документов',
                    )}`
                  : 'Откройте базу знаний'}
                {assistant.botUsername ? ` · @${assistant.botUsername}` : ''}
              </p>
            </div>

            <Button asChild variant="ghost" size="sm" className="shrink-0">
              <Link
                to={`/workspaces/${workspaceId}/assistants/${assistant.id}?tab=knowledge`}
                aria-label={`База знаний ассистента ${assistant.name}`}
              >
                Открыть
                <ArrowRight />
              </Link>
            </Button>
          </GlassCard>
        ))}
      </div>
    </div>
  )
}
