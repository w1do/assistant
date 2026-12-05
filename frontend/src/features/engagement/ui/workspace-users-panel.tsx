import { ArrowRight, Ban, RefreshCw, ShieldAlert, TriangleAlert, UsersRound } from 'lucide-react'
import { Link } from 'react-router-dom'

import { useAssistants } from '@/features/assistants/hooks'
import { AssistantAvatar } from '@/features/assistants/ui/assistant-avatar'
import { getErrorMessage } from '@/shared/api/errors'
import { pluralize } from '@/shared/lib/format'
import { Badge } from '@/shared/ui/badge'
import { Button } from '@/shared/ui/button'
import { EmptyState } from '@/shared/ui/empty-state'
import { GlassCard } from '@/shared/ui/glass-card'
import { Skeleton } from '@/shared/ui/skeleton'

import { useWorkspaceBotUserStats } from '../hooks'

export function WorkspaceUsersPanel({
  workspaceId,
  canManage,
}: {
  workspaceId: string
  canManage: boolean
}) {
  const assistantsQuery = useAssistants(workspaceId)
  const assistantIds = canManage
    ? (assistantsQuery.data?.map((assistant) => assistant.id) ?? [])
    : []
  const statsQueries = useWorkspaceBotUserStats(workspaceId, assistantIds)

  if (!canManage) {
    return (
      <EmptyState
        icon={ShieldAlert}
        title="Раздел доступен администраторам"
        description="Пользователей бота видят владелец и администратор проекта."
      />
    )
  }

  if (assistantsQuery.isPending) {
    return (
      <div className="grid gap-3 sm:grid-cols-2" aria-busy="true">
        {Array.from({ length: 2 }).map((_, index) => (
          <div key={index} className="glass-subtle flex items-center gap-3 rounded-2xl p-4">
            <Skeleton className="size-10 rounded-xl" />
            <div className="flex-1 space-y-2">
              <Skeleton className="h-3.5 w-32" />
              <Skeleton className="h-3 w-24" />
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
        title="Не удалось загрузить пользователей"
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
        icon={UsersRound}
        title="Пользователей бота пока нет"
        description="Создайте ассистента и подключите бота — после первых сообщений здесь появится сводка."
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
      <div>
        <h2 className="flex items-center gap-2 text-lg font-semibold text-foreground">
          <UsersRound className="size-5 text-primary" aria-hidden />
          Пользователи бота
        </h2>
        <p className="mt-1 text-sm text-muted-foreground">
          Сводка по ассистентам проекта. Откройте ассистента, чтобы посмотреть базу, теги и
          историю диалогов.
        </p>
      </div>

      <div className="grid gap-3 sm:grid-cols-2">
        {assistantsQuery.data.map((assistant, index) => {
          const stats = statsQueries[index]
          const total = stats?.data?.total ?? 0
          const blocked =
            stats?.data?.items.filter((user) => user.isBlocked).length ?? 0

          return (
            <GlassCard key={assistant.id} interactive className="flex items-center gap-3 p-4">
              <AssistantAvatar assistant={assistant} className="size-10" />

              <div className="min-w-0 flex-1">
                <p className="truncate text-sm font-medium text-foreground">{assistant.name}</p>
                {stats?.isPending ? (
                  <Skeleton className="mt-1 h-3 w-28" />
                ) : stats?.isError ? (
                  <p className="mt-0.5 text-xs text-destructive">Не удалось загрузить</p>
                ) : (
                  <p className="mt-0.5 flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-muted-foreground">
                    <span>
                      {total} {pluralize(total, 'пользователь', 'пользователя', 'пользователей')}
                    </span>
                    {blocked > 0 ? (
                      <Badge
                        variant="outline"
                        className="rounded-full border-destructive/30 bg-destructive/10 text-[10px] text-destructive"
                      >
                        <Ban className="size-2.5" aria-hidden />
                        заблокировали: {blocked}
                      </Badge>
                    ) : null}
                  </p>
                )}
              </div>

              <Button asChild variant="ghost" size="sm" className="shrink-0">
                <Link
                  to={`/workspaces/${workspaceId}/assistants/${assistant.id}?tab=users`}
                  aria-label={`Пользователи ассистента ${assistant.name}`}
                >
                  Открыть
                  <ArrowRight />
                </Link>
              </Button>
            </GlassCard>
          )
        })}
      </div>
    </div>
  )
}
