import {
  ChevronLeft,
  ChevronRight,
  Loader2,
  RefreshCw,
  ScrollText,
  TriangleAlert,
} from 'lucide-react'
import { useState } from 'react'

import type { RequestChannel, RequestLog, RequestStatus } from '@/entities/request-log'
import {
  requestChannelLabels,
  requestStatusLabels,
} from '@/entities/request-log'
import { getErrorMessage } from '@/shared/api/errors'
import { cn } from '@/shared/lib/cn'
import { formatDateTime } from '@/shared/lib/format'
import { formatMoney } from '@/shared/lib/money'
import { Badge } from '@/shared/ui/badge'
import { Button } from '@/shared/ui/button'
import { EmptyState } from '@/shared/ui/empty-state'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/shared/ui/select'
import { Skeleton } from '@/shared/ui/skeleton'

import { useRequestLogs } from '../hooks'
import { DEFAULT_REQUEST_LOGS_PAGE_SIZE } from '../lib/filters'
import { RequestLogDetailsDialog } from './request-log-details-dialog'

const CHANNELS: RequestChannel[] = ['telegram', 'api', 'avito', 'max']
const STATUSES: RequestStatus[] = ['pending', 'succeeded', 'failed']
const ALL = 'all'

const ROW_GRID =
  'grid w-full grid-cols-1 gap-2 border-b border-white/[0.06] px-3 py-3 text-left transition-colors last:border-0 hover:bg-white/[0.03] md:grid-cols-[140px_100px_minmax(0,1fr)_120px_90px_110px_28px] md:items-center md:gap-3'

function statusBadgeClass(status: RequestStatus): string {
  if (status === 'succeeded') {
    return 'border-success/35 bg-success/12 text-success'
  }
  if (status === 'failed') {
    return 'border-destructive/35 bg-destructive/12 text-destructive'
  }
  return 'border-white/12 bg-white/[0.04] text-muted-foreground'
}

interface RequestLogsPanelProps {
  workspaceId: string
  assistantId: string
}

export function RequestLogsPanel({ workspaceId, assistantId }: RequestLogsPanelProps) {
  const [channel, setChannel] = useState<RequestChannel | null>(null)
  const [status, setStatus] = useState<RequestStatus | null>(null)
  const [page, setPage] = useState(1)
  const [selectedLog, setSelectedLog] = useState<RequestLog | null>(null)

  const filters = { channel, status, page, pageSize: DEFAULT_REQUEST_LOGS_PAGE_SIZE }
  const logsQuery = useRequestLogs(workspaceId, assistantId, filters)

  const logs = logsQuery.data ?? []
  const hasNextPage = logs.length === DEFAULT_REQUEST_LOGS_PAGE_SIZE
  const filtersActive = channel !== null || status !== null

  const changeChannel = (value: string) => {
    setChannel(value === ALL ? null : (value as RequestChannel))
    setPage(1)
  }

  const changeStatus = (value: string) => {
    setStatus(value === ALL ? null : (value as RequestStatus))
    setPage(1)
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2">
          <Select value={channel ?? ALL} onValueChange={changeChannel}>
            <SelectTrigger size="sm" aria-label="Канал запроса" className="w-[170px]">
              <SelectValue placeholder="Все каналы" />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value={ALL}>Все каналы</SelectItem>
              {CHANNELS.map((item) => (
                <SelectItem key={item} value={item}>
                  {requestChannelLabels[item]}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>

          <Select value={status ?? ALL} onValueChange={changeStatus}>
            <SelectTrigger size="sm" aria-label="Статус запроса" className="w-[170px]">
              <SelectValue placeholder="Все статусы" />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value={ALL}>Все статусы</SelectItem>
              {STATUSES.map((item) => (
                <SelectItem key={item} value={item}>
                  {requestStatusLabels[item]}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>

          {filtersActive ? (
            <Button
              type="button"
              variant="ghost"
              size="sm"
              onClick={() => {
                setChannel(null)
                setStatus(null)
                setPage(1)
              }}
            >
              Сбросить
            </Button>
          ) : null}
        </div>

        <div className="flex items-center gap-2">
          {logsQuery.isFetching ? (
            <span className="flex items-center gap-1.5 text-xs text-muted-foreground">
              <Loader2 className="size-3.5 animate-spin" aria-hidden />
              Обновляем…
            </span>
          ) : null}
          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={() => void logsQuery.refetch()}
            disabled={logsQuery.isFetching}
          >
            <RefreshCw className={logsQuery.isFetching ? 'animate-spin' : undefined} />
            Обновить
          </Button>
        </div>
      </div>

      <div className="overflow-hidden rounded-2xl border border-white/8">
        <div className="hidden grid-cols-[140px_100px_minmax(0,1fr)_120px_90px_110px_28px] gap-3 border-b border-white/8 bg-white/[0.03] px-3 py-2 text-[11px] tracking-wide text-muted-foreground uppercase md:grid">
          <span>Время</span>
          <span>Канал</span>
          <span>Вопрос</span>
          <span>Статус</span>
          <span>Ответ, мс</span>
          <span>Списано</span>
          <span className="sr-only">Открыть</span>
        </div>

        {logsQuery.isPending ? (
          <div className="space-y-2 p-3" aria-busy="true">
            {Array.from({ length: 5 }).map((_, index) => (
              <div key={index} className="flex items-center gap-3 px-1 py-2">
                <Skeleton className="h-3.5 w-24" />
                <Skeleton className="h-3.5 flex-1" />
                <Skeleton className="h-5 w-20 rounded-full" />
              </div>
            ))}
          </div>
        ) : logsQuery.isError ? (
          <div className="p-3">
            <EmptyState
              compact
              icon={TriangleAlert}
              title="Не удалось загрузить журнал"
              description={getErrorMessage(logsQuery.error)}
              action={
                <Button
                  size="sm"
                  variant="outline"
                  onClick={() => void logsQuery.refetch()}
                  disabled={logsQuery.isFetching}
                >
                  <RefreshCw className={logsQuery.isFetching ? 'animate-spin' : undefined} />
                  Повторить
                </Button>
              }
            />
          </div>
        ) : logs.length === 0 ? (
          <div className="p-3">
            {page > 1 ? (
              <EmptyState
                compact
                icon={ScrollText}
                title="Больше записей нет"
                description="На этой странице журнала ничего нет — вернитесь к предыдущей."
                action={
                  <Button
                    size="sm"
                    variant="outline"
                    onClick={() => setPage((current) => Math.max(1, current - 1))}
                  >
                    <ChevronLeft />
                    Назад
                  </Button>
                }
              />
            ) : (
              <EmptyState
                compact
                icon={ScrollText}
                title={filtersActive ? 'По фильтрам ничего не найдено' : 'Запросов пока нет'}
                description={
                  filtersActive
                    ? 'Измените канал или статус и повторите поиск.'
                    : 'Здесь появятся запросы из Telegram и по API с ответами и списаниями.'
                }
              />
            )}
          </div>
        ) : (
          logs.map((log) => (
            <button
              key={log.id}
              type="button"
              onClick={() => setSelectedLog(log)}
              className={ROW_GRID}
            >
              <span className="text-xs text-muted-foreground">{formatDateTime(log.createdAt)}</span>

              <Badge
                variant="outline"
                className="w-fit rounded-full border-white/12 bg-white/[0.04] px-2 py-0.5 text-[11px] text-muted-foreground"
              >
                {requestChannelLabels[log.channel]}
              </Badge>

              <span className="min-w-0">
                <span className="block truncate text-sm text-foreground">{log.question}</span>
                {log.status === 'failed' && log.errorMessage ? (
                  <span
                    className="block truncate text-[11px] text-destructive/80"
                    title={log.errorMessage}
                  >
                    {log.errorMessage}
                  </span>
                ) : null}
                {log.isFallback ? (
                  <span className="text-[11px] text-muted-foreground">ответ по базе знаний</span>
                ) : null}
              </span>

              <Badge
                variant="outline"
                className={cn(
                  'w-fit rounded-full px-2 py-0.5 text-[11px]',
                  statusBadgeClass(log.status),
                )}
              >
                {requestStatusLabels[log.status]}
              </Badge>

              <span className="text-xs text-muted-foreground">
                {log.durationMs === null ? '—' : log.durationMs}
              </span>

              <span className="text-xs text-foreground">{formatMoney(log.chargedMinor)}</span>

              <ChevronRight className="hidden size-4 text-muted-foreground md:block" aria-hidden />
            </button>
          ))
        )}
      </div>

      {logs.length > 0 || page > 1 ? (
        <div className="flex items-center justify-between gap-3">
          <span className="text-xs text-muted-foreground">Страница {page}</span>
          <div className="flex items-center gap-2">
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => setPage((current) => Math.max(1, current - 1))}
              disabled={page === 1 || logsQuery.isFetching}
              aria-label="Предыдущая страница"
            >
              <ChevronLeft />
              Назад
            </Button>
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => setPage((current) => current + 1)}
              disabled={!hasNextPage || logsQuery.isFetching}
              aria-label="Следующая страница"
            >
              Дальше
              <ChevronRight />
            </Button>
          </div>
        </div>
      ) : null}

      <RequestLogDetailsDialog log={selectedLog} onClose={() => setSelectedLog(null)} />
    </div>
  )
}
