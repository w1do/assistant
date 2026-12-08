import { ChevronLeft, ChevronRight, Inbox, Loader2, RefreshCw, TriangleAlert } from 'lucide-react'
import { useState } from 'react'
import { toast } from 'sonner'

import type { Lead, LeadDeliveryStatus, LeadStatus } from '@/entities/lead'
import {
  leadDeliveryIssue,
  leadDeliveryStatusLabels,
  leadSourceLabels,
  leadStatusLabels,
} from '@/entities/lead'
import { getErrorMessage } from '@/shared/api/errors'
import { cn } from '@/shared/lib/cn'
import { formatDateTime } from '@/shared/lib/format'
import { Badge } from '@/shared/ui/badge'
import { Button } from '@/shared/ui/button'
import { EmptyState } from '@/shared/ui/empty-state'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/shared/ui/select'
import { Skeleton } from '@/shared/ui/skeleton'

import { useLeads, useResendLead, useUpdateLeadStatus } from '../hooks'
import { leadDeliveryBadgeClass, leadStatusBadgeClass } from '../lib/badges'
import { DEFAULT_LEADS_PAGE_SIZE } from '../lib/filters'
import { LeadDetailsDialog } from './lead-details-dialog'

const STATUSES: LeadStatus[] = ['new', 'confirmed', 'declined']
const DELIVERY_STATUSES: LeadDeliveryStatus[] = [
  'pending',
  'delivered',
  'partial',
  'failed',
  'no_admins',
]
const ALL = 'all'

const GRID_COLUMNS = 'md:grid-cols-[110px_minmax(0,1fr)_140px_140px_110px_90px_110px_130px_24px]'
const ROW_GRID = cn(
  'grid w-full grid-cols-1 gap-2 border-b border-white/[0.06] px-3 py-3 text-left transition-colors last:border-0 hover:bg-white/[0.03] md:items-center md:gap-3',
  GRID_COLUMNS,
)

interface LeadsPanelProps {
  workspaceId: string
  assistantId: string
  canManage: boolean
}

export function LeadsPanel({ workspaceId, assistantId, canManage }: LeadsPanelProps) {
  const [status, setStatus] = useState<LeadStatus | null>(null)
  const [deliveryStatus, setDeliveryStatus] = useState<LeadDeliveryStatus | null>(null)
  const [page, setPage] = useState(1)
  const [selectedLead, setSelectedLead] = useState<Lead | null>(null)

  const filters = { status, deliveryStatus, page, pageSize: DEFAULT_LEADS_PAGE_SIZE }
  const leadsQuery = useLeads(workspaceId, assistantId, filters)
  const resendMutation = useResendLead(workspaceId, assistantId)
  const statusMutation = useUpdateLeadStatus(workspaceId, assistantId)

  const leads = leadsQuery.data ?? []
  const hasNextPage = leads.length === DEFAULT_LEADS_PAGE_SIZE
  const filtersActive = status !== null || deliveryStatus !== null
  const deciding = statusMutation.isPending ? (statusMutation.variables?.status ?? null) : null

  const changeStatus = (value: string) => {
    setStatus(value === ALL ? null : (value as LeadStatus))
    setPage(1)
  }

  const changeDeliveryStatus = (value: string) => {
    setDeliveryStatus(value === ALL ? null : (value as LeadDeliveryStatus))
    setPage(1)
  }

  const handleResend = async () => {
    if (!selectedLead) {
      return
    }

    try {
      const lead = await resendMutation.mutateAsync(selectedLead.id)
      setSelectedLead(lead)
      toast.success('Заявка отправлена повторно', {
        description: leadDeliveryStatusLabels[lead.deliveryStatus],
      })
    } catch (error) {
      toast.error('Не удалось отправить заявку', {
        description: getErrorMessage(error),
      })
    }
  }

  const handleDecide = async (nextStatus: LeadStatus) => {
    if (!selectedLead) {
      return
    }

    try {
      const lead = await statusMutation.mutateAsync({ leadId: selectedLead.id, status: nextStatus })
      setSelectedLead(lead)
      toast.success(nextStatus === 'confirmed' ? 'Заявка подтверждена' : 'Заявка отклонена')
    } catch (error) {
      toast.error('Не удалось изменить статус заявки', {
        description: getErrorMessage(error),
      })
    }
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2">
          <Select value={status ?? ALL} onValueChange={changeStatus}>
            <SelectTrigger size="sm" aria-label="Статус заявки" className="w-[170px]">
              <SelectValue placeholder="Все статусы" />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value={ALL}>Все статусы</SelectItem>
              {STATUSES.map((item) => (
                <SelectItem key={item} value={item}>
                  {leadStatusLabels[item]}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>

          <Select value={deliveryStatus ?? ALL} onValueChange={changeDeliveryStatus}>
            <SelectTrigger size="sm" aria-label="Доставка заявки" className="w-[190px]">
              <SelectValue placeholder="Любая доставка" />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value={ALL}>Любая доставка</SelectItem>
              {DELIVERY_STATUSES.map((item) => (
                <SelectItem key={item} value={item}>
                  {leadDeliveryStatusLabels[item]}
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
                setStatus(null)
                setDeliveryStatus(null)
                setPage(1)
              }}
            >
              Сбросить
            </Button>
          ) : null}
        </div>

        <div className="flex items-center gap-2">
          {leadsQuery.isFetching ? (
            <span className="flex items-center gap-1.5 text-xs text-muted-foreground">
              <Loader2 className="size-3.5 animate-spin" aria-hidden />
              Обновляем…
            </span>
          ) : null}
          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={() => void leadsQuery.refetch()}
            disabled={leadsQuery.isFetching}
          >
            <RefreshCw className={leadsQuery.isFetching ? 'animate-spin' : undefined} />
            Обновить
          </Button>
        </div>
      </div>

      <div className="overflow-hidden rounded-2xl border border-white/8">
        <div
          className={cn(
            'hidden gap-3 border-b border-white/8 bg-white/[0.03] px-3 py-2 text-[11px] tracking-wide text-muted-foreground uppercase md:grid',
            GRID_COLUMNS,
          )}
        >
          <span>Дата</span>
          <span>Клиент</span>
          <span>Контакт</span>
          <span>Услуга</span>
          <span>Время</span>
          <span>Источник</span>
          <span>Статус</span>
          <span>Доставка</span>
          <span className="sr-only">Открыть</span>
        </div>

        {leadsQuery.isPending ? (
          <div className="space-y-2 p-3" aria-busy="true">
            {Array.from({ length: 5 }).map((_, index) => (
              <div key={index} className="flex items-center gap-3 px-1 py-2">
                <Skeleton className="h-3.5 w-24" />
                <Skeleton className="h-3.5 flex-1" />
                <Skeleton className="h-5 w-24 rounded-full" />
              </div>
            ))}
          </div>
        ) : leadsQuery.isError ? (
          <div className="p-3">
            <EmptyState
              compact
              icon={TriangleAlert}
              title="Не удалось загрузить заявки"
              description={getErrorMessage(leadsQuery.error)}
              action={
                <Button
                  size="sm"
                  variant="outline"
                  onClick={() => void leadsQuery.refetch()}
                  disabled={leadsQuery.isFetching}
                >
                  <RefreshCw className={leadsQuery.isFetching ? 'animate-spin' : undefined} />
                  Повторить
                </Button>
              }
            />
          </div>
        ) : leads.length === 0 ? (
          <div className="p-3">
            {page > 1 ? (
              <EmptyState
                compact
                icon={Inbox}
                title="Больше заявок нет"
                description="На этой странице заявок ничего нет — вернитесь к предыдущей."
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
                icon={Inbox}
                title={filtersActive ? 'По фильтрам ничего не найдено' : 'Заявок пока нет'}
                description={
                  filtersActive
                    ? 'Измените статус или доставку и повторите поиск.'
                    : 'Здесь появятся заявки, собранные ассистентом в диалоге и в сценариях.'
                }
              />
            )}
          </div>
        ) : (
          leads.map((lead) => {
            const issue = leadDeliveryIssue(lead)

            return (
              <button
                key={lead.id}
                type="button"
                onClick={() => setSelectedLead(lead)}
                className={ROW_GRID}
              >
                <span className="text-xs text-muted-foreground">
                  {formatDateTime(lead.createdAt)}
                </span>

                <span className="truncate text-sm text-foreground">
                  {lead.clientName ?? 'Клиент без имени'}
                </span>

                <span className="truncate text-xs text-muted-foreground">
                  {lead.contact ?? '—'}
                </span>

                <span className="truncate text-xs text-foreground">{lead.service ?? '—'}</span>

                <span className="truncate text-xs text-muted-foreground">
                  {lead.preferredTime ?? '—'}
                </span>

                <Badge
                  variant="outline"
                  className="w-fit rounded-full border-white/12 bg-white/[0.04] px-2 py-0.5 text-[11px] text-muted-foreground"
                >
                  {leadSourceLabels[lead.source]}
                </Badge>

                <Badge
                  variant="outline"
                  className={cn(
                    'w-fit rounded-full px-2 py-0.5 text-[11px]',
                    leadStatusBadgeClass(lead.status),
                  )}
                >
                  {leadStatusLabels[lead.status]}
                </Badge>

                <span className="min-w-0">
                  <Badge
                    variant="outline"
                    className={cn(
                      'w-fit rounded-full px-2 py-0.5 text-[11px]',
                      leadDeliveryBadgeClass(lead.deliveryStatus),
                    )}
                  >
                    {leadDeliveryStatusLabels[lead.deliveryStatus]}
                  </Badge>
                  {issue ? (
                    <span
                      className="mt-1 block truncate text-[11px] text-destructive"
                      title={issue}
                    >
                      {issue}
                    </span>
                  ) : null}
                </span>

                <ChevronRight
                  className="hidden size-4 text-muted-foreground md:block"
                  aria-hidden
                />
              </button>
            )
          })
        )}
      </div>

      {leads.length > 0 || page > 1 ? (
        <div className="flex items-center justify-between gap-3">
          <span className="text-xs text-muted-foreground">Страница {page}</span>
          <div className="flex items-center gap-2">
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => setPage((current) => Math.max(1, current - 1))}
              disabled={page === 1 || leadsQuery.isFetching}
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
              disabled={!hasNextPage || leadsQuery.isFetching}
              aria-label="Следующая страница"
            >
              Дальше
              <ChevronRight />
            </Button>
          </div>
        </div>
      ) : null}

      <LeadDetailsDialog
        lead={selectedLead}
        canManage={canManage}
        resending={resendMutation.isPending}
        deciding={deciding}
        onResend={() => void handleResend()}
        onDecide={(nextStatus) => void handleDecide(nextStatus)}
        onClose={() => setSelectedLead(null)}
      />
    </div>
  )
}
