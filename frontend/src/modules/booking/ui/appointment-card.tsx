import { CalendarClock, Loader2, MessageSquare, Phone, UserRound } from 'lucide-react'
import { useState } from 'react'
import { toast } from 'sonner'

import { getErrorMessage } from '@/shared/api/errors'
import { cn } from '@/shared/lib/cn'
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

import { useAppointmentAction, useBookingAppointment } from '../hooks'
import {
  appointmentActorLabels,
  appointmentEventLabels,
  appointmentStatusLabels,
  channelLabel,
  isAppointmentPending,
  type AppointmentDetail,
  type AppointmentEvent,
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
  const actionMutation = useAppointmentAction(workspaceId, assistantId)
  const [declineOpen, setDeclineOpen] = useState(false)
  const [reason, setReason] = useState('')
  const pending = isAppointmentPending(appointment.status)
  const canAct = canEdit && pending

  const run = async (action: 'confirm' | 'decline' | 'cancel', withReason?: string) => {
    try {
      await actionMutation.mutateAsync({
        appointmentId: appointment.id,
        action,
        reason: withReason,
      })
      setDeclineOpen(false)
      setReason('')
      toast.success(
        action === 'confirm'
          ? 'Заявка подтверждена'
          : action === 'decline'
            ? 'Заявка отклонена'
            : 'Запись отменена',
        {
          description: action === 'confirm' ? 'Клиент получит уведомление' : 'Слот снова свободен',
        },
      )
    } catch (error) {
      toast.error('Не удалось изменить заявку', { description: getErrorMessage(error) })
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

        {appointment.pendingSlot ? (
          <div className="rounded-xl border border-warning/25 bg-warning/[0.07] p-2.5 text-xs">
            <p className="font-medium text-foreground">Запрошен перенос</p>
            <p className="mt-1 text-muted-foreground">
              Было: {formatSlotRange(appointment.slot.startsAt, appointment.slot.endsAt, timezone)}
            </p>
            <p className="text-muted-foreground">
              Станет:{' '}
              {formatSlotRange(
                appointment.pendingSlot.startsAt,
                appointment.pendingSlot.endsAt,
                timezone,
              )}
            </p>
          </div>
        ) : null}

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

      {declineOpen ? (
        <div className="space-y-2 rounded-xl border border-white/10 bg-white/[0.03] p-3">
          <Label htmlFor="booking-decline-reason">Причина отказа</Label>
          <Textarea
            id="booking-decline-reason"
            className="min-h-20"
            value={reason}
            placeholder="Например: это время занято другой записью"
            onChange={(event) => setReason(event.target.value)}
          />
          <FieldHint className="mt-0">
            Клиент увидит причину в уведомлении. Поле можно оставить пустым.
          </FieldHint>
          <div className="flex flex-wrap gap-2">
            <Button
              type="button"
              variant="destructive"
              size="sm"
              disabled={actionMutation.isPending}
              onClick={() => void run('decline', reason)}
            >
              {actionMutation.isPending ? <Loader2 className="animate-spin" /> : null}
              Отправить отказ
            </Button>
            <Button
              type="button"
              variant="ghost"
              size="sm"
              disabled={actionMutation.isPending}
              onClick={() => setDeclineOpen(false)}
            >
              Назад
            </Button>
          </div>
        </div>
      ) : null}

      <DialogFooter className="gap-2">
        {canAct && !declineOpen ? (
          <>
            <Button
              type="button"
              variant="outline"
              disabled={actionMutation.isPending}
              onClick={() => setDeclineOpen(true)}
            >
              Отклонить
            </Button>
            <Button
              type="button"
              disabled={actionMutation.isPending}
              onClick={() => void run('confirm')}
            >
              {actionMutation.isPending ? <Loader2 className="animate-spin" /> : null}
              Подтвердить
            </Button>
          </>
        ) : null}

        {canEdit && appointment.status === 'confirmed' ? (
          <Button
            type="button"
            variant="destructive"
            disabled={actionMutation.isPending}
            onClick={() => void run('cancel')}
          >
            Отменить запись
          </Button>
        ) : null}

        {!canEdit ? (
          <p className="text-[11px] text-muted-foreground">
            Роль «Редактор»: карточка доступна только для просмотра.
          </p>
        ) : null}
      </DialogFooter>
    </div>
  )
}

/** Карточка заявки: клиент, канал, слот, история событий и решения администратора. */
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
