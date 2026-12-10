import {
  CalendarClock,
  ChevronLeft,
  ChevronRight,
  Plus,
  RefreshCw,
  TriangleAlert,
} from 'lucide-react'
import { useMemo, useState } from 'react'
import { toast } from 'sonner'

import type { ModuleAssistantTabProps } from '@/modules/registry'
import { getErrorMessage } from '@/shared/api/errors'
import { Badge } from '@/shared/ui/badge'
import { Button } from '@/shared/ui/button'
import { ConfirmDialog } from '@/shared/ui/confirm-dialog'
import { EmptyState } from '@/shared/ui/empty-state'
import { FieldHint } from '@/shared/ui/field-hint'
import { Input } from '@/shared/ui/input'
import { Skeleton } from '@/shared/ui/skeleton'

import {
  useBookingAppointments,
  useBookingSettings,
  useBookingSlots,
  useCloseSlot,
  useReleaseSlot,
} from '../hooks'
import { browserTimezone } from '../model/schedule'
import { slotStatusLabels, type Slot, type SlotStatus } from '../model/types'
import {
  addDays,
  buildWeekGrid,
  dayLabel,
  formatSlotRange,
  startOfWeek,
  todayDateKey,
} from '../model/week'
import { AddSlotDialog } from './add-slot-dialog'
import { AppointmentCard } from './appointment-card'
import { BookingWeekGrid } from './booking-week-grid'
import { slotStatusStyles } from './status-styles'

const LEGEND_STATUSES: readonly SlotStatus[] = ['free', 'held', 'busy', 'closed']
const DEFAULT_SLOT_DURATION_MINUTES = 60
const DEFAULT_SLOT_TIME = '10:00'

interface SlotDraft {
  date: string
  time: string
}

/** Вкладка «Записи»: календарь слотов недели, записи в ожидании оплаты и действия администратора. */
export function BookingTab({ workspaceId, assistantId, canEdit }: ModuleAssistantTabProps) {
  const [weekStart, setWeekStart] = useState(() => startOfWeek(todayDateKey(browserTimezone())))
  const [slotDraft, setSlotDraft] = useState<SlotDraft | null>(null)
  const [appointmentId, setAppointmentId] = useState<string | null>(null)
  const [releaseTarget, setReleaseTarget] = useState<Slot | null>(null)

  const weekEnd = addDays(weekStart, 6)
  const slotsQuery = useBookingSlots(workspaceId, assistantId, weekStart, weekEnd)
  const settingsQuery = useBookingSettings(workspaceId, assistantId)
  const awaitingQuery = useBookingAppointments(workspaceId, assistantId, {
    status: 'awaiting_payment',
  })
  const closeMutation = useCloseSlot(workspaceId, assistantId)
  const releaseMutation = useReleaseSlot(workspaceId, assistantId)

  const timezone = slotsQuery.data?.timezone ?? settingsQuery.data?.timezone ?? browserTimezone()
  const grid = useMemo(
    () => buildWeekGrid(slotsQuery.data?.items ?? [], timezone, weekStart),
    [slotsQuery.data, timezone, weekStart],
  )

  const awaitingAppointments = awaitingQuery.data ?? []
  const defaultDuration = settingsQuery.data?.slotDurationMinutes ?? DEFAULT_SLOT_DURATION_MINUTES
  const defaultTime = settingsQuery.data?.workStart ?? DEFAULT_SLOT_TIME
  const slotMutationPending = closeMutation.isPending || releaseMutation.isPending

  const handleNavigate = (direction: -1 | 1) => {
    setWeekStart((current) => addDays(current, direction * 7))
  }

  const handleCloseSlot = (slotId: string) => {
    closeMutation.mutate(slotId, {
      onSuccess: () => toast.success('Слот закрыт', { description: 'Он недоступен для записи' }),
      onError: (error) =>
        toast.error('Не удалось закрыть слот', { description: getErrorMessage(error) }),
    })
  }

  const handleReleaseSlot = (slot: Slot) => {
    releaseMutation.mutate(slot.id, {
      onSuccess: () => {
        setReleaseTarget(null)
        toast.success('Слот освобождён', { description: 'Время снова доступно для записи' })
      },
      onError: (error) =>
        toast.error('Не удалось освободить слот', { description: getErrorMessage(error) }),
    })
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2">
          <Button
            type="button"
            variant="outline"
            size="icon-sm"
            aria-label="Предыдущая неделя"
            onClick={() => handleNavigate(-1)}
          >
            <ChevronLeft />
          </Button>
          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={() => setWeekStart(startOfWeek(todayDateKey(timezone)))}
          >
            Сегодня
          </Button>
          <Button
            type="button"
            variant="outline"
            size="icon-sm"
            aria-label="Следующая неделя"
            onClick={() => handleNavigate(1)}
          >
            <ChevronRight />
          </Button>
          <Input
            type="date"
            className="w-40"
            aria-label="Неделя с даты"
            value={weekStart}
            onChange={(event) => {
              if (event.target.value) {
                setWeekStart(startOfWeek(event.target.value))
              }
            }}
          />
          <span className="text-xs text-muted-foreground">
            {dayLabel(weekStart)} — {dayLabel(weekEnd)}
          </span>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <span className="text-[11px] text-muted-foreground">Часовой пояс: {timezone}</span>
          {canEdit ? (
            <Button
              type="button"
              size="sm"
              onClick={() =>
                setSlotDraft({ date: startOfWeek(todayDateKey(timezone)), time: defaultTime })
              }
            >
              <Plus />
              Добавить слот
            </Button>
          ) : null}
        </div>
      </div>

      <div className="flex flex-wrap items-center gap-3 text-[11px] text-muted-foreground">
        {LEGEND_STATUSES.map((status) => (
          <span key={status} className="inline-flex items-center gap-1.5">
            <span
              className={`size-2.5 rounded-full border ${slotStatusStyles[status].dot}`}
              aria-hidden
            />
            {slotStatusLabels[status]}
          </span>
        ))}
      </div>

      <div className="rounded-2xl border border-warning/25 bg-warning/[0.06] p-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <p className="flex items-center gap-2 text-sm font-medium text-foreground">
            <CalendarClock className="size-4 text-warning" aria-hidden />
            Ждут оплату
            <Badge
              variant="outline"
              className="rounded-full border-warning/35 bg-warning/12 px-2 text-[11px] text-warning"
            >
              {awaitingAppointments.length}
            </Badge>
          </p>
          {awaitingQuery.isError ? (
            <span className="text-[11px] text-destructive">
              {getErrorMessage(awaitingQuery.error, 'Не удалось загрузить записи')}
            </span>
          ) : null}
        </div>

        {awaitingQuery.isPending ? (
          <Skeleton className="mt-2 h-10 rounded-xl" />
        ) : awaitingAppointments.length === 0 ? (
          <p className="mt-1 text-xs text-muted-foreground">
            Записей без оплаты нет: все клиенты оплатили или время оплаты истекло.
          </p>
        ) : (
          <ul className="mt-2 space-y-1.5">
            {awaitingAppointments.map((appointment) => (
              <li key={appointment.id}>
                <button
                  type="button"
                  className="flex w-full flex-wrap items-baseline justify-between gap-2 rounded-xl border border-white/8 bg-white/[0.03] px-2.5 py-1.5 text-left text-xs transition-colors hover:border-white/16"
                  onClick={() => setAppointmentId(appointment.id)}
                >
                  <span className="text-foreground">{appointment.clientName || 'Клиент'}</span>
                  <span className="text-muted-foreground">
                    {formatSlotRange(appointment.slot.startsAt, appointment.slot.endsAt, timezone)}
                  </span>
                </button>
              </li>
            ))}
          </ul>
        )}

        {canEdit && awaitingAppointments.length > 0 ? (
          <FieldHint className="mt-2">
            Откройте запись, чтобы посмотреть чек и отменить её. Пока клиент не оплатил, слот
            остаётся за ним.
          </FieldHint>
        ) : null}
      </div>

      {slotsQuery.isPending ? (
        <Skeleton className="h-64 rounded-2xl" />
      ) : slotsQuery.isError ? (
        <EmptyState
          icon={TriangleAlert}
          title="Не удалось загрузить календарь"
          description={getErrorMessage(
            slotsQuery.error,
            'Слоты недоступны: обновите страницу и попробуйте ещё раз.',
          )}
          action={
            <Button
              variant="outline"
              onClick={() => void slotsQuery.refetch()}
              disabled={slotsQuery.isFetching}
            >
              <RefreshCw className={slotsQuery.isFetching ? 'animate-spin' : undefined} />
              Повторить
            </Button>
          }
        />
      ) : grid.times.length === 0 ? (
        <EmptyState
          icon={CalendarClock}
          title="На эту неделю слотов нет"
          description="Слоты создаются по графику ассистента. Проверьте рабочие дни и часы в настройках модуля или добавьте слот вручную."
          action={
            canEdit ? (
              <Button
                variant="outline"
                onClick={() => setSlotDraft({ date: weekStart, time: defaultTime })}
              >
                <Plus />
                Добавить слот
              </Button>
            ) : undefined
          }
        />
      ) : (
        <BookingWeekGrid
          grid={grid}
          canEdit={canEdit}
          busy={slotMutationPending}
          onOpenAppointment={setAppointmentId}
          onCloseSlot={handleCloseSlot}
          onReleaseSlot={setReleaseTarget}
          onAddSlot={(date, time) => setSlotDraft({ date, time })}
        />
      )}

      <p className="text-[11px] leading-relaxed text-muted-foreground">
        Все времена показаны в часовом поясе ассистента ({timezone}).
        {canEdit ? '' : ' Роль «Редактор»: календарь доступен только для просмотра.'}
      </p>

      <AddSlotDialog
        open={slotDraft !== null}
        onOpenChange={(open) => {
          if (!open) {
            setSlotDraft(null)
          }
        }}
        workspaceId={workspaceId}
        assistantId={assistantId}
        timezone={timezone}
        date={slotDraft?.date ?? weekStart}
        time={slotDraft?.time ?? defaultTime}
        durationMinutes={defaultDuration}
      />

      <AppointmentCard
        workspaceId={workspaceId}
        assistantId={assistantId}
        timezone={timezone}
        appointmentId={appointmentId}
        canEdit={canEdit}
        onOpenChange={(open) => {
          if (!open) {
            setAppointmentId(null)
          }
        }}
      />

      <ConfirmDialog
        open={releaseTarget !== null}
        onOpenChange={(open) => {
          if (!open) {
            setReleaseTarget(null)
          }
        }}
        title="Освободить слот?"
        description={
          releaseTarget?.appointment
            ? `Заявка будет отменена, клиент получит уведомление. Слот ${
                releaseTarget
                  ? formatSlotRange(releaseTarget.startsAt, releaseTarget.endsAt, timezone)
                  : ''
              } снова станет доступен для записи.`
            : 'Слот снова станет доступен для записи клиентов.'
        }
        confirmLabel="Освободить слот"
        destructive={Boolean(releaseTarget?.appointment)}
        pending={releaseMutation.isPending}
        onConfirm={() => {
          if (releaseTarget) {
            handleReleaseSlot(releaseTarget)
          }
        }}
      />

      {slotsQuery.isFetching && !slotsQuery.isPending ? (
        <p className="text-[11px] text-muted-foreground" aria-live="polite">
          Обновляем календарь…
        </p>
      ) : null}

      {settingsQuery.isError ? (
        <p className="text-[11px] text-muted-foreground">
          График ассистента недоступен: {getErrorMessage(settingsQuery.error)}. Работает последняя
          загруженная сетка.
        </p>
      ) : null}
    </div>
  )
}
