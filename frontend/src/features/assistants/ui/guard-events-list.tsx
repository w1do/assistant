import { Loader2, RefreshCw, ShieldCheck, TriangleAlert } from 'lucide-react'

import { guardEventKindLabels, guardEventReasonLabels } from '@/entities/assistant'
import { getErrorMessage } from '@/shared/api/errors'
import { cn } from '@/shared/lib/cn'
import { formatDateTime } from '@/shared/lib/format'
import { Badge } from '@/shared/ui/badge'
import { Button } from '@/shared/ui/button'
import { EmptyState } from '@/shared/ui/empty-state'
import { Skeleton } from '@/shared/ui/skeleton'

import { useAssistantGuardEvents } from '../hooks'
import { truncateGuardSnippet } from '../lib/guard-events'

interface GuardEventsListProps {
  workspaceId: string
  assistantId: string
}

export function GuardEventsList({ workspaceId, assistantId }: GuardEventsListProps) {
  const eventsQuery = useAssistantGuardEvents(workspaceId, assistantId)
  const events = eventsQuery.data ?? []

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <p className="text-sm font-medium text-foreground">Последние срабатывания</p>
          <p className="mt-0.5 text-xs text-muted-foreground">
            Гарды проверяют запрос до модели и ответ после. Список обновляется при открытии вкладки
            и по кнопке.
          </p>
        </div>
        <div className="flex items-center gap-2">
          {eventsQuery.isFetching ? (
            <span className="flex items-center gap-1.5 text-xs text-muted-foreground">
              <Loader2 className="size-3.5 animate-spin" aria-hidden />
              Обновляем…
            </span>
          ) : null}
          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={() => void eventsQuery.refetch()}
            disabled={eventsQuery.isFetching}
          >
            <RefreshCw className={eventsQuery.isFetching ? 'animate-spin' : undefined} />
            Обновить
          </Button>
        </div>
      </div>

      {eventsQuery.isPending ? (
        <div className="space-y-2" aria-busy="true">
          {Array.from({ length: 3 }).map((_, index) => (
            <Skeleton key={index} className="h-12 rounded-xl" />
          ))}
        </div>
      ) : eventsQuery.isError ? (
        <EmptyState
          compact
          icon={TriangleAlert}
          title="Не удалось загрузить срабатывания"
          description={getErrorMessage(eventsQuery.error)}
          action={
            <Button
              type="button"
              size="sm"
              variant="outline"
              onClick={() => void eventsQuery.refetch()}
              disabled={eventsQuery.isFetching}
            >
              <RefreshCw className={eventsQuery.isFetching ? 'animate-spin' : undefined} />
              Повторить
            </Button>
          }
        />
      ) : events.length === 0 ? (
        <EmptyState
          compact
          icon={ShieldCheck}
          title="Срабатываний пока нет"
          description="Запросы и ответы нарушали правила: код, уязвимости или уход от темы. Пока такие сообщения не блокировались."
        />
      ) : (
        <ul className="space-y-2">
          {events.map((event) => (
            <li
              key={event.id}
              className="flex flex-wrap items-start gap-x-3 gap-y-1 rounded-xl border border-white/8 bg-white/[0.02] px-3 py-2"
            >
              <span className="text-xs whitespace-nowrap text-muted-foreground">
                {formatDateTime(event.createdAt)}
              </span>
              <Badge
                variant="outline"
                className={cn(
                  'w-fit rounded-full px-2 py-0.5 text-[11px]',
                  event.kind === 'out'
                    ? 'border-warning/35 bg-warning/12 text-warning'
                    : 'border-white/12 bg-white/[0.04] text-muted-foreground',
                )}
              >
                {guardEventKindLabels[event.kind]}
              </Badge>
              <span className="min-w-0 flex-1 text-xs">
                <span className="block font-medium text-foreground">
                  {guardEventReasonLabels[event.reason] ?? event.reason}
                </span>
                {event.snippet ? (
                  <span className="mt-0.5 block text-muted-foreground">
                    {truncateGuardSnippet(event.snippet)}
                  </span>
                ) : null}
              </span>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
