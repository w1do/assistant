import type { Lead, LeadStatus } from '@/entities/lead'
import {
  formatDeliveryError,
  leadChannelLabels,
  leadDeliveryIssue,
  leadDeliveryStatusLabels,
  leadSourceLabels,
  leadStatusLabels,
} from '@/entities/lead'
import { cn } from '@/shared/lib/cn'
import { formatDateTime } from '@/shared/lib/format'
import { Badge } from '@/shared/ui/badge'
import { Button } from '@/shared/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/shared/ui/dialog'
import { FieldHint } from '@/shared/ui/field-hint'

import { leadDeliveryBadgeClass, leadStatusBadgeClass } from '../lib/badges'

interface LeadDetailsDialogProps {
  lead: Lead | null
  canManage: boolean
  resending: boolean
  deciding: LeadStatus | null
  onResend: () => void
  onDecide: (status: LeadStatus) => void
  onClose: () => void
}

function DetailRow({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex items-baseline justify-between gap-4 border-b border-white/[0.06] py-2 last:border-0">
      <dt className="shrink-0 text-xs text-muted-foreground">{label}</dt>
      <dd className="min-w-0 text-right text-xs break-words text-foreground">{value}</dd>
    </div>
  )
}

function formatDetailValue(value: unknown): string {
  if (value === null || value === undefined || value === '') {
    return '—'
  }
  return typeof value === 'string' ? value : JSON.stringify(value)
}

export function LeadDetailsDialog({
  lead,
  canManage,
  resending,
  deciding,
  onResend,
  onDecide,
  onClose,
}: LeadDetailsDialogProps) {
  if (!lead) {
    return null
  }

  const pending = resending || deciding !== null
  const details = Object.entries(lead.details)
  const issue = leadDeliveryIssue(lead)

  return (
    <Dialog
      open
      onOpenChange={(open) => {
        if (!open) {
          onClose()
        }
      }}
    >
      <DialogContent className="glass-panel gap-4 border-white/12 sm:max-w-2xl">
        <DialogHeader className="gap-2">
          <DialogTitle>Заявка от {formatDateTime(lead.createdAt)}</DialogTitle>
          <DialogDescription>
            {lead.clientName ?? 'Клиент без имени'} · {leadChannelLabels[lead.channel]} ·{' '}
            {leadSourceLabels[lead.source]}
          </DialogDescription>
        </DialogHeader>

        <div className="flex flex-wrap items-center gap-2">
          <Badge
            variant="outline"
            className={cn(
              'w-fit rounded-full px-2 py-0.5 text-[11px]',
              leadStatusBadgeClass(lead.status),
            )}
          >
            {leadStatusLabels[lead.status]}
          </Badge>
          <Badge
            variant="outline"
            className={cn(
              'w-fit rounded-full px-2 py-0.5 text-[11px]',
              leadDeliveryBadgeClass(lead.deliveryStatus),
            )}
          >
            {leadDeliveryStatusLabels[lead.deliveryStatus]}
          </Badge>
        </div>

        <div className="max-h-[60vh] space-y-4 overflow-y-auto pr-1">
          <dl className="rounded-xl border border-white/8 px-3 py-1">
            <DetailRow label="Клиент" value={lead.clientName ?? '—'} />
            <DetailRow label="Контакт" value={lead.contact ?? '—'} />
            <DetailRow label="Услуга" value={lead.service ?? '—'} />
            <DetailRow label="Удобное время" value={lead.preferredTime ?? '—'} />
            <DetailRow label="Пользователь канала" value={lead.externalUserId} />
            <DetailRow label="Создана" value={formatDateTime(lead.createdAt)} />
            <DetailRow label="Обновлена" value={formatDateTime(lead.updatedAt)} />
            <DetailRow
              label="Доставлена"
              value={lead.deliveredAt ? formatDateTime(lead.deliveredAt) : '—'}
            />
            <DetailRow
              label="Решение принял"
              value={lead.decidedBy === null ? '—' : String(lead.decidedBy)}
            />
          </dl>

          {lead.comment ? (
            <div>
              <p className="mb-1 text-xs tracking-wide text-muted-foreground uppercase">
                Комментарий
              </p>
              <p className="rounded-xl border border-white/8 bg-white/[0.03] px-3 py-2 text-sm leading-relaxed whitespace-pre-wrap text-foreground">
                {lead.comment}
              </p>
            </div>
          ) : null}

          <div>
            <p className="mb-1 text-xs tracking-wide text-muted-foreground uppercase">
              Детали заявки
            </p>
            {details.length > 0 ? (
              <dl className="rounded-xl border border-white/8 px-3 py-1">
                {details.map(([key, value]) => (
                  <DetailRow key={key} label={key} value={formatDetailValue(value)} />
                ))}
              </dl>
            ) : (
              <p className="text-xs text-muted-foreground">Дополнительных полей нет</p>
            )}
          </div>

          <div>
            <p className="mb-1 text-xs tracking-wide text-muted-foreground uppercase">Доставка</p>
            <p className="text-xs text-muted-foreground">
              Получили администраторов: {lead.deliveredCount}
            </p>
            {lead.deliveryErrors.length > 0 ? (
              <ul className="mt-2 space-y-1">
                {lead.deliveryErrors.map((error, index) => (
                  <li
                    key={`${error.chatId ?? 'none'}-${index}`}
                    className="rounded-xl border border-destructive/25 bg-destructive/8 px-3 py-1.5 text-xs text-destructive"
                  >
                    {formatDeliveryError(error)}
                  </li>
                ))}
              </ul>
            ) : null}
            {issue && lead.deliveryErrors.length === 0 ? (
              <FieldHint tone="error">{issue}</FieldHint>
            ) : null}
          </div>
        </div>

        {canManage ? (
          <DialogFooter className="gap-2">
            <Button type="button" variant="outline" onClick={onResend} disabled={pending}>
              Отправить повторно
            </Button>
            {lead.status !== 'confirmed' ? (
              <Button type="button" onClick={() => onDecide('confirmed')} disabled={pending}>
                Подтвердить
              </Button>
            ) : null}
            {lead.status !== 'declined' ? (
              <Button
                type="button"
                variant="destructive"
                onClick={() => onDecide('declined')}
                disabled={pending}
              >
                Отклонить
              </Button>
            ) : null}
          </DialogFooter>
        ) : null}
      </DialogContent>
    </Dialog>
  )
}
