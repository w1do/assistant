import { ArrowRight, Megaphone, RefreshCw, ShieldAlert, TriangleAlert } from 'lucide-react'
import { Link } from 'react-router-dom'

import {
  broadcastProgress,
  broadcastStatusLabels,
  isBroadcastActive,
  type BroadcastStatus,
} from '@/entities/broadcast'
import { useAssistants } from '@/features/assistants/hooks'
import { AssistantAvatar } from '@/features/assistants/ui/assistant-avatar'
import { getErrorMessage } from '@/shared/api/errors'
import { cn } from '@/shared/lib/cn'
import { Button } from '@/shared/ui/button'
import { EmptyState } from '@/shared/ui/empty-state'
import { GlassCard } from '@/shared/ui/glass-card'
import { Skeleton } from '@/shared/ui/skeleton'

import { useWorkspaceBroadcasts } from '../hooks'

const STATUS_STYLES: Record<BroadcastStatus, string> = {
  draft: 'border-white/12 bg-white/[0.04] text-muted-foreground',
  queued: 'border-sky-400/30 bg-sky-400/10 text-sky-200',
  sending: 'border-primary/35 bg-primary/12 text-foreground',
  done: 'border-success/35 bg-success/10 text-success',
  failed: 'border-destructive/35 bg-destructive/10 text-destructive',
  cancelled: 'border-white/12 bg-white/[0.03] text-muted-foreground',
}

export function WorkspaceBroadcastsPanel({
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
  const broadcastsQueries = useWorkspaceBroadcasts(workspaceId, assistantIds)

  if (!canManage) {
    return (
      <EmptyState
        icon={ShieldAlert}
        title="Раздел доступен администраторам"
        description="Рассылки видят и запускают владелец и администратор проекта."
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
        title="Не удалось загрузить рассылки"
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
        icon={Megaphone}
        title="Рассылок пока нет"
        description="Создайте ассистента и запустите рассылку по базе пользователей бота."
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
          <Megaphone className="size-5 text-primary" aria-hidden />
          Рассылки проекта
        </h2>
        <p className="mt-1 text-sm text-muted-foreground">
          Последняя рассылка по каждому ассистенту. Прогресс и отмена — на странице ассистента.
        </p>
      </div>

      <div className="grid gap-3 sm:grid-cols-2">
        {assistantsQuery.data.map((assistant, index) => {
          const query = broadcastsQueries[index]
          const latest = query?.data?.[0]

          return (
            <GlassCard key={assistant.id} className="space-y-3 p-4">
              <div className="flex items-center gap-3">
                <AssistantAvatar assistant={assistant} className="size-10" />
                <div className="min-w-0 flex-1">
                  <p className="truncate text-sm font-medium text-foreground">{assistant.name}</p>
                  <p className="truncate text-xs text-muted-foreground">
                    {assistant.botUsername ? `@${assistant.botUsername}` : 'Бот не подключён'}
                  </p>
                </div>
                {latest ? (
                  <span
                    className={cn(
                      'rounded-full border px-2 py-0.5 text-[10px]',
                      STATUS_STYLES[latest.status],
                    )}
                  >
                    {broadcastStatusLabels[latest.status]}
                  </span>
                ) : null}
              </div>

              {query?.isPending ? (
                <Skeleton className="h-2 w-full rounded-full" />
              ) : latest ? (
                <div className="space-y-1.5">
                  <div
                    role="progressbar"
                    aria-label="Прогресс рассылки"
                    aria-valuemin={0}
                    aria-valuemax={100}
                    aria-valuenow={broadcastProgress(latest)}
                    className="h-2 overflow-hidden rounded-full bg-white/[0.06]"
                  >
                    <div
                      className="h-full rounded-full bg-primary"
                      style={{ width: `${broadcastProgress(latest)}%` }}
                    />
                  </div>
                  <p className="text-xs text-muted-foreground">
                    {latest.tag ? `тег «${latest.tag}»` : 'все пользователи'} ·{' '}
                    {latest.sent + latest.failed + latest.blocked} из {latest.total}
                    {isBroadcastActive(latest.status) ? ' · идёт отправка' : ''}
                  </p>
                </div>
              ) : (
                <p className="text-xs text-muted-foreground">Рассылок ещё не было</p>
              )}

              <Button asChild variant="ghost" size="sm" className="w-full justify-between">
                <Link
                  to={`/workspaces/${workspaceId}/assistants/${assistant.id}?tab=broadcasts`}
                  aria-label={`Рассылки ассистента ${assistant.name}`}
                >
                  Открыть рассылки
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
