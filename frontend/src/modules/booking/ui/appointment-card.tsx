import {
  CalendarClock,
  Loader2,
  MessageSquare,
  Phone,
  ReceiptText,
  ShieldCheck,
  UserRound,
} from 'lucide-react'
import { useState } from 'react'
import { toast } from 'sonner'

import { getErrorMessage } from '@/shared/api/errors'
import { cn } from '@/shared/lib/cn'
import { MINOR_PER_RUBLE, formatMoney } from '@/shared/lib/money'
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
import { Label } from '@/shared/ui/label'
import { Skeleton } from '@/shared/ui/skeleton'
import { Textarea } from '@/shared/ui/textarea'

import { useAcceptReceiptReview, useBookingAppointment, useCancelAppointment } from '../hooks'
import {
  appointmentActorLabels,
  appointmentEventLabels,
  appointmentStatusLabels,
  canAcceptReceipt,
  canCancelAppointment,
  channelLabel,
  type AppointmentDetail,
  type AppointmentEvent,
  type ReceiptCheck,
} from '../model/types'
import { formatDateTimeInZone, formatSlotRange } from '../model/week'
import { appointmentStatusStyles } from './status-styles'

interface AppointmentCardProps {
  workspaceId: string
  assistantId: string
  /** Часовой пояс ассистента: в нём показываются слоты заявки. */
  timezone: string
  /** null закрывает карточку. */
  appointmentId: string | null
  canEdit: boolean
  onOpenChange: (open: boolean) => void
}

function payloadReason(payload: unknown): string | null {
  if (payload && typeof payload === 'object' && 'reason' in payload) {
    const reason = (payload as { reason?: unknown }).reason
    if (typeof reason === 'string' && reason.trim()) {
      return reason.trim()
    }
  }

  return null
}

/** Сумма записи приходит в рублях, формат денег в панели — в минорных единицах. */
function formatAmount(rubles: number): string {
  return formatMoney(rubles * MINOR_PER_RUBLE)
}

/** Строка «подпись — значение» в блоке предоплаты. */
function PaymentRow({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-0.5">
      <dt className="text-[11px] text-muted-foreground">{label}</dt>
      <dd className="text-xs text-foreground">{value}</dd>
    </div>
  )
}

function ReceiptResult({
  receiptCheck,
  timezone,
}: {
  receiptCheck: ReceiptCheck
  timezone: string
}) {
  const accepted = receiptCheck.verdict === 'accepted'

  return (
    <div
      className={cn(
        'mt-2 rounded-xl border p-2.5 text-xs',
        accepted
          ? 'border-success/25 bg-success/[0.07]'
          : 'border-destructive/25 bg-destructive/[0.07]',
      )}
    >
      <p className="flex items-center gap-1.5 font-medium text-foreground">
        <ReceiptText className="size-3.5" aria-hidden />
        Проверка чека: {accepted ? 'чек принят' : 'чек не принят'}
      </p>
      <dl className="mt-1.5 space-y-0.5">
        {receiptCheck.reason ? <PaymentRow label="Причина" value={receiptCheck.reason} /> : null}
        {receiptCheck.amount !== null ? (
          <PaymentRow label="Сумма в чеке" value={formatAmount(receiptCheck.amount)} />
        ) : null}
        {receiptCheck.recipient ? (
          <PaymentRow label="Получатель в чеке" value={receiptCheck.recipient} />
        ) : null}
        {receiptCheck.paidAt ? (
          <PaymentRow
            label="Дата оплаты"
            value={formatDateTimeInZone(receiptCheck.paidAt, timezone)}
          />
        ) : null}
        <PaymentRow
          label="Проверен"
          value={formatDateTimeInZone(receiptCheck.checkedAt, timezone)}
        />
      </dl>
    </div>
  )
}

interface ReceiptReviewDialogProps {
  workspaceId: string
  assistantId: string
  appointmentId: string
  open: boolean
  onOpenChange: (open: boolean) => void
}

/** Ручное принятие чека: причина обязательна, она попадает в журнал записи. */
function ReceiptReviewDialog({
  workspaceId,
  assistantId,
  appointmentId,
  open,
  onOpenChange,
}: ReceiptReviewDialogProps) {
  const [reason, setReason] = useState('')
  const acceptMutation = useAcceptReceiptReview(workspaceId, assistantId)
  const trimmed = reason.trim()

  const handleAccept = async () => {
    if (!trimmed) {
      return
    }

    try {
      await acceptMutation.mutateAsync({ appointmentId, reason: trimmed })
      toast.success('Чек принят вручную', {
        description: 'Запись подтверждена, клиент получил уведомление',
      })
      setReason('')
      onOpenChange(false)
    } catch (error) {
      toast.error('Не удалось принять чек', { description: getErrorMessage(error) })
    }
  }

  return (
    <Dialog
      open={open}
      onOpenChange={(nextOpen) => {
        if (!nextOpen) {
          setReason('')
        }
        onOpenChange(nextOpen)
      }}
    >
      <DialogContent className="glass-panel gap-4 border-white/12 sm:max-w-md">
        <DialogHeader className="gap-2">
          <DialogTitle>Принять чек вручную</DialogTitle>
          <DialogDescription className="leading-relaxed">
            Запись станет подтверждённой, слот — занятым, клиент получит уведомление.
            Причина нужна для журнала: по ней видно, почему чек приняли без автопроверки.
          </DialogDescription>
        </DialogHeader>

        <div className="space-y-2">
          <Label htmlFor="receipt-review-reason">Причина</Label>
          <Textarea
            id="receipt-review-reason"
            value={reason}
            maxLength={500}
            placeholder="Например: сумма и получатель сверены вручную по чеку"
            onChange={(event) => setReason(event.target.value)}
          />
          <FieldHint>Причина обязательна: без неё сервер отклонит принятие чека.</FieldHint>
        </div>

        <DialogFooter className="gap-2">
          <Button type="button" variant="ghost" onClick={() => onOpenChange(false)}>
            Отмена
          </Button>
          <Button
            type="button"
            disabled={!trimmed || acceptMutation.isPending}
            onClick={() => void handleAccept()}
          >
            {acceptMutation.isPending ? <Loader2 className="animate-spin" /> : null}
            Принять чек
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

function EventRow({ event, timezone }: { event: AppointmentEvent; timezone: string }) {
  const reason = payloadReason(event.payload)

  return (
    <li className="flex flex-wrap items-baseline justify-between gap-x-2 gap-y-0.5">
      <span className="text-xs text-foreground">
        {appointmentEventLabels[event.kind]}
        {reason ? <span className="text-muted-foreground"> · {reason}</span> : null}
      </span>
      <span className="text-[11px] text-muted-foreground">
        {appointmentActorLabels[event.actor]} · {formatDateTimeInZone(event.createdAt, timezone)}
      </span>
    </li>
  )
}

interface AppointmentBodyProps extends Omit<
  AppointmentCardProps,
  'appointmentId' | 'onOpenChange'
> {
  appointment: AppointmentDetail
}

function AppointmentBody({
  workspaceId,
  assistantId,
  timezone,
  canEdit,
  appointment,
}: AppointmentBodyProps) {
  const cancelMutation = useCancelAppointment(workspaceId, assistantId)
  const [reviewOpen, setReviewOpen] = useState(false)

  const handleCancel = async () => {
    try {
      await cancelMutation.mutateAsync({ appointmentId: appointment.id })
      toast.success('Запись отменена', { description: 'Слот снова свободен' })
    } catch (error) {
      toast.error('Не удалось отменить запись', { description: getErrorMessage(error) })
    }
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2">
        <Badge
          variant="outline"
          className={cn(
            'rounded-full border px-2.5 py-0.5 text-[11px]',
            appointmentStatusStyles[appointment.status],
          )}
        >
          {appointmentStatusLabels[appointment.status]}
        </Badge>
        {appointment.receiptReview ? (
          <Badge
            variant="outline"
            className="rounded-full border-warning/35 bg-warning/12 px-2.5 py-0.5 text-[11px] text-warning"
          >
            Чек на проверке
          </Badge>
        ) : null}
        <span className="text-[11px] text-muted-foreground">
          создана {formatDateTimeInZone(appointment.createdAt, timezone)}
        </span>
      </div>

      <dl className="grid gap-2 text-sm">
        <div className="flex items-start gap-2">
          <UserRound className="mt-0.5 size-4 shrink-0 text-muted-foreground" aria-hidden />
          <div>
            <dt className="text-[11px] tracking-wide text-muted-foreground uppercase">Клиент</dt>
            <dd className="text-foreground">{appointment.clientName || '—'}</dd>
          </div>
        </div>

        <div className="flex items-start gap-2">
          <Phone className="mt-0.5 size-4 shrink-0 text-muted-foreground" aria-hidden />
          <div>
            <dt className="text-[11px] tracking-wide text-muted-foreground uppercase">
              Контакт · {channelLabel(appointment.clientChannel)}
            </dt>
            <dd className="text-foreground">{appointment.clientContact || '—'}</dd>
          </div>
        </div>

        <div className="flex items-start gap-2">
          <CalendarClock className="mt-0.5 size-4 shrink-0 text-muted-foreground" aria-hidden />
          <div>
            <dt className="text-[11px] tracking-wide text-muted-foreground uppercase">Слот</dt>
            <dd className="text-foreground">
              {formatSlotRange(appointment.slot.startsAt, appointment.slot.endsAt, timezone)}
            </dd>
          </div>
        </div>

        <div className="flex items-start gap-2">
          <MessageSquare className="mt-0.5 size-4 shrink-0 text-muted-foreground" aria-hidden />
          <div>
            <dt className="text-[11px] tracking-wide text-muted-foreground uppercase">
              Комментарий
            </dt>
            <dd className="text-foreground">{appointment.comment || '—'}</dd>
          </div>
        </div>
      </dl>

      {appointment.amount !== null || appointment.receiptCheck ? (
        <div className="rounded-xl border border-white/10 bg-white/[0.03] p-3">
          <p className="flex items-center gap-1.5 text-[11px] font-medium tracking-wide text-muted-foreground uppercase">
            <ReceiptText className="size-3.5" aria-hidden />
            Предоплата
          </p>
          <dl className="mt-2 space-y-1">
            <PaymentRow
              label="Сумма"
              value={appointment.amount === null ? '—' : formatAmount(appointment.amount)}
            />
            <PaymentRow
              label="Оплатить до"
              value={
                appointment.paymentDeadline
                  ? formatDateTimeInZone(appointment.paymentDeadline, timezone)
                  : '—'
              }
            />
            <PaymentRow
              label="Оплачено"
              value={appointment.paidAt ? formatDateTimeInZone(appointment.paidAt, timezone) : '—'}
            />
            <PaymentRow label="Попыток с чеком" value={String(appointment.receiptAttempts)} />
          </dl>
          {appointment.receiptCheck ? (
            <ReceiptResult receiptCheck={appointment.receiptCheck} timezone={timezone} />
          ) : null}
        </div>
      ) : null}

      {appointment.receiptReview ? (
        <div className="rounded-xl border border-warning/30 bg-warning/[0.07] p-3">
          <p className="flex items-center gap-1.5 text-[11px] font-medium tracking-wide text-warning uppercase">
            <ShieldCheck className="size-3.5" aria-hidden />
            Чек на проверке
          </p>
          <p className="mt-1.5 text-xs text-muted-foreground">
            Автопроверка не смогла разобрать чек, поэтому запись пока не подтверждена.
            Проверьте чек и примите его вручную — причина попадёт в журнал записи.
          </p>
          {canEdit ? (
            <Button
              type="button"
              variant="outline"
              className="mt-2.5 w-full"
              onClick={() => setReviewOpen(true)}
            >
              Принять чек вручную
            </Button>
          ) : null}
        </div>
      ) : null}

      <div>
        <p className="text-[11px] font-medium tracking-wide text-muted-foreground uppercase">
          История событий
        </p>
        {appointment.events.length > 0 ? (
          <ol className="mt-2 space-y-1.5 border-l border-white/10 pl-3">
            {appointment.events.map((event) => (
              <EventRow key={event.id} event={event} timezone={timezone} />
            ))}
          </ol>
        ) : (
          <p className="mt-1 text-xs text-muted-foreground">Событий пока нет</p>
        )}
      </div>

      <DialogFooter className="gap-2">
        {canEdit && canCancelAppointment(appointment.status) ? (
          <Button
            type="button"
            variant="destructive"
            disabled={cancelMutation.isPending}
            onClick={() => void handleCancel()}
          >
            {cancelMutation.isPending ? <Loader2 className="animate-spin" /> : null}
            Отменить запись
          </Button>
        ) : null}

        {!canEdit ? (
          <p className="text-[11px] text-muted-foreground">
            Роль «Редактор»: карточка доступна только для просмотра.
          </p>
        ) : null}
      </DialogFooter>

      <ReceiptReviewDialog
        workspaceId={workspaceId}
        assistantId={assistantId}
        appointmentId={appointment.id}
        open={reviewOpen && canAcceptReceipt(appointment)}
        onOpenChange={setReviewOpen}
      />
    </div>
  )
}

/** Карточка записи: клиент, слот, предоплата с проверкой чека и история событий. */
export function AppointmentCard({
  workspaceId,
  assistantId,
  timezone,
  appointmentId,
  canEdit,
  onOpenChange,
}: AppointmentCardProps) {
  const appointmentQuery = useBookingAppointment(workspaceId, assistantId, appointmentId)

  return (
    <Dialog open={appointmentId !== null} onOpenChange={onOpenChange}>
      <DialogContent className="glass-panel max-h-[85vh] gap-4 overflow-y-auto border-white/12 sm:max-w-lg">
        <DialogHeader className="gap-2">
          <DialogTitle>Заявка на запись</DialogTitle>
          <DialogDescription className="leading-relaxed">
            {appointmentQuery.data
              ? `${appointmentQuery.data.clientName || 'Клиент'} · ${appointmentStatusLabels[appointmentQuery.data.status]}`
              : 'Данные заявки и история её событий'}
          </DialogDescription>
        </DialogHeader>

        {appointmentQuery.isPending ? (
          <div className="space-y-2" aria-busy="true">
            <Skeleton className="h-5 w-40" />
            <Skeleton className="h-24 rounded-2xl" />
            <Skeleton className="h-16 rounded-2xl" />
          </div>
        ) : appointmentQuery.isError ? (
          <div className="space-y-3">
            <FieldHint tone="error" className="mt-0">
              {getErrorMessage(
                appointmentQuery.error,
                'Заявка не найдена или у вашей учётной записи нет доступа.',
              )}
            </FieldHint>
            <Button variant="outline" onClick={() => void appointmentQuery.refetch()}>
              Повторить
            </Button>
          </div>
        ) : (
          <AppointmentBody
            workspaceId={workspaceId}
            assistantId={assistantId}
            timezone={timezone}
            canEdit={canEdit}
            appointment={appointmentQuery.data}
          />
        )}
      </DialogContent>
    </Dialog>
  )
}
