import { Lock, Plus, Unlock } from 'lucide-react'

import { cn } from '@/shared/lib/cn'
import { Button } from '@/shared/ui/button'

import { channelLabel, slotStatusLabels, type Slot } from '../model/types'
import { cellKey, type WeekGrid, type WeekGridDay } from '../model/week'
import { slotStatusStyles } from './status-styles'

interface BookingWeekGridProps {
  grid: WeekGrid
  canEdit: boolean
  /** Идёт мутация слота: повторные действия блокируются. */
  busy: boolean
  onOpenAppointment: (appointmentId: string) => void
  onCloseSlot: (slotId: string) => void
  onReleaseSlot: (slot: Slot) => void
  onAddSlot: (day: string, time: string) => void
}

interface SlotCellProps {
  slot: Slot
  time: string
  day: WeekGridDay
  canEdit: boolean
  busy: boolean
  onOpenAppointment: (appointmentId: string) => void
  onCloseSlot: (slotId: string) => void
  onReleaseSlot: (slot: Slot) => void
}

function SlotCell({
  slot,
  time,
  day,
  canEdit,
  busy,
  onOpenAppointment,
  onCloseSlot,
  onReleaseSlot,
}: SlotCellProps) {
  const appointment = slot.appointment
  const canRelease = slot.status === 'closed' || slot.status === 'busy'

  return (
    <div
      data-status={slot.status}
      data-slot-id={slot.id}
      className={cn(
        'flex items-start gap-1 rounded-xl border px-2 py-1.5',
        slotStatusStyles[slot.status].cell,
      )}
    >
      {appointment ? (
        <button
          type="button"
          className="min-w-0 flex-1 text-left"
          aria-label={`Заявка: ${appointment.clientName}, ${day.label} ${time}`}
          onClick={() => onOpenAppointment(appointment.id)}
        >
          <span className="block truncate text-xs font-medium">{appointment.clientName}</span>
          <span className="block truncate text-[11px] text-muted-foreground">
            {appointment.clientContact}
          </span>
          <span className="block truncate text-[10px] text-muted-foreground">
            {slotStatusLabels[slot.status]} · {channelLabel(appointment.clientChannel)}
          </span>
        </button>
      ) : (
        <div className="min-w-0 flex-1">
          <span className="block text-xs">{slotStatusLabels[slot.status]}</span>
          {slot.source === 'manual' ? (
            <span className="block text-[10px] text-muted-foreground">вне сетки</span>
          ) : null}
        </div>
      )}

      {canEdit && slot.status === 'free' ? (
        <Button
          type="button"
          variant="ghost"
          size="icon-xs"
          aria-label={`Закрыть слот ${day.label} ${time}`}
          disabled={busy}
          onClick={() => onCloseSlot(slot.id)}
        >
          <Lock />
        </Button>
      ) : null}

      {canEdit && canRelease ? (
        <Button
          type="button"
          variant="ghost"
          size="icon-xs"
          aria-label={`Освободить слот ${day.label} ${time}`}
          disabled={busy}
          onClick={() => onReleaseSlot(slot)}
        >
          <Unlock />
        </Button>
      ) : null}
    </div>
  )
}

/** Сетка недели: колонки — дни в часовом поясе ассистента, строки — времена слотов. */
export function BookingWeekGrid({
  grid,
  canEdit,
  busy,
  onOpenAppointment,
  onCloseSlot,
  onReleaseSlot,
  onAddSlot,
}: BookingWeekGridProps) {
  return (
    <div className="overflow-x-auto rounded-2xl border border-white/8">
      <table className="w-full min-w-[720px] border-collapse text-xs">
        <caption className="sr-only">
          Календарь слотов на неделю, часовой пояс {grid.timezone}
        </caption>
        <thead>
          <tr className="bg-white/[0.03]">
            <th scope="col" className="w-20 px-2 py-2 text-left font-medium text-muted-foreground">
              Время
            </th>
            {grid.days.map((day) => (
              <th key={day.key} scope="col" className="px-2 py-2 text-left font-medium">
                <span className="block text-foreground">{day.weekday}</span>
                <span className="block text-[11px] font-normal text-muted-foreground">
                  {day.label}
                </span>
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {grid.times.map((time) => (
            <tr key={time} className="border-t border-white/6">
              <th
                scope="row"
                className="px-2 py-1.5 text-left align-top font-normal text-muted-foreground tabular-nums"
              >
                {time}
              </th>
              {grid.days.map((day) => {
                const slots = grid.cells.get(cellKey(day.key, time)) ?? []

                return (
                  <td key={day.key} className="px-1 py-1 align-top">
                    {slots.length > 0 ? (
                      <div className="space-y-1">
                        {slots.map((slot) => (
                          <SlotCell
                            key={slot.id}
                            slot={slot}
                            time={time}
                            day={day}
                            canEdit={canEdit}
                            busy={busy}
                            onOpenAppointment={onOpenAppointment}
                            onCloseSlot={onCloseSlot}
                            onReleaseSlot={onReleaseSlot}
                          />
                        ))}
                      </div>
                    ) : canEdit ? (
                      <Button
                        type="button"
                        variant="ghost"
                        size="icon-xs"
                        className="text-muted-foreground/60 hover:text-foreground"
                        aria-label={`Добавить слот: ${day.weekday} ${day.label}, ${time}`}
                        onClick={() => onAddSlot(day.key, time)}
                      >
                        <Plus />
                      </Button>
                    ) : (
                      <span className="block px-1 text-muted-foreground/40">—</span>
                    )}
                  </td>
                )
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
