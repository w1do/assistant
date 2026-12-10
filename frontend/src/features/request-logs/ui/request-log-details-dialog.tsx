import type { RequestLog } from '@/entities/request-log'
import { requestChannelLabels, requestStatusLabels } from '@/entities/request-log'
import { formatDateTime } from '@/shared/lib/format'
import { formatMoney } from '@/shared/lib/money'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from '@/shared/ui/dialog'
import { FieldHint } from '@/shared/ui/field-hint'

interface RequestLogDetailsDialogProps {
  log: RequestLog | null
  onClose: () => void
}

function DetailRow({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex items-baseline justify-between gap-4 border-b border-white/[0.06] py-2 last:border-0">
      <dt className="text-xs text-muted-foreground">{label}</dt>
      <dd className="min-w-0 text-right text-xs text-foreground">{value}</dd>
    </div>
  )
}

export function RequestLogDetailsDialog({ log, onClose }: RequestLogDetailsDialogProps) {
  if (!log) {
    return null
  }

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
          <DialogTitle>Запрос от {formatDateTime(log.createdAt)}</DialogTitle>
          <DialogDescription>
            {requestChannelLabels[log.channel]} · {requestStatusLabels[log.status]}
            {log.externalUserId ? ` · ${log.externalUserId}` : ''}
          </DialogDescription>
        </DialogHeader>

        <div className="space-y-3">
          <div>
            <p className="mb-1 text-xs tracking-wide text-muted-foreground uppercase">Вопрос</p>
            <p className="rounded-xl border border-white/8 bg-white/[0.03] px-3 py-2 text-sm leading-relaxed whitespace-pre-wrap text-foreground">
              {log.question}
            </p>
          </div>
          <div>
            <p className="mb-1 text-xs tracking-wide text-muted-foreground uppercase">Ответ</p>
            <p className="rounded-xl border border-white/8 bg-white/[0.03] px-3 py-2 text-sm leading-relaxed whitespace-pre-wrap text-foreground">
              {log.answer ?? 'Ассистент не вернул ответ'}
            </p>
          </div>
        </div>

        {log.status === 'failed' && (log.errorCode || log.errorMessage) ? (
          <FieldHint tone="error" className="mt-0">
            {log.errorCode ? (
              <>
                Код ошибки: <span className="font-mono">{log.errorCode}</span>
              </>
            ) : null}
            {log.errorMessage ? (
              <span className="block break-words">{log.errorMessage}</span>
            ) : null}
          </FieldHint>
        ) : null}

        <dl className="rounded-xl border border-white/8 px-3 py-1">
          <DetailRow label="Длительность" value={log.durationMs === null ? '—' : `${log.durationMs} мс`} />
          <DetailRow label="Списано" value={formatMoney(log.chargedMinor)} />
          <DetailRow
            label="Цена запроса"
            value={
              log.basePriceMinor === log.priceMinor
                ? formatMoney(log.priceMinor)
                : `${formatMoney(log.priceMinor)} (базовая ${formatMoney(log.basePriceMinor)})`
            }
          />
          <DetailRow label="Сценарий" value={log.scenarioId ?? '—'} />
          <DetailRow label="Нода" value={log.nodeId ?? '—'} />
          <DetailRow label="Fallback" value={log.isFallback ? 'да' : 'нет'} />
        </dl>
      </DialogContent>
    </Dialog>
  )
}
