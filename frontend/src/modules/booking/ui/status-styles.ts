import type { AppointmentStatus, SlotStatus } from '../model/types'

interface StatusStyle {
  /** Фон и рамка ячейки/плашки. */
  cell: string
  /** Точка в легенде. */
  dot: string
}

export const slotStatusStyles: Record<SlotStatus, StatusStyle> = {
  free: {
    cell: 'border-success/30 bg-success/[0.08] text-foreground',
    dot: 'border-success/50 bg-success/70',
  },
  pending: {
    cell: 'border-warning/40 bg-warning/[0.10] text-foreground',
    dot: 'border-warning/60 bg-warning/80',
  },
  busy: {
    cell: 'border-primary/40 bg-primary/[0.10] text-foreground',
    dot: 'border-primary/60 bg-primary/80',
  },
  closed: {
    cell: 'border-white/10 bg-white/[0.03] text-muted-foreground',
    dot: 'border-white/25 bg-white/25',
  },
}

export const appointmentStatusStyles: Record<AppointmentStatus, string> = {
  pending: 'border-warning/35 bg-warning/12 text-warning',
  confirmed: 'border-success/35 bg-success/12 text-success',
  declined: 'border-destructive/35 bg-destructive/12 text-destructive',
  cancelled: 'border-white/12 bg-white/[0.04] text-muted-foreground',
  completed: 'border-white/10 bg-white/[0.03] text-muted-foreground',
  reschedule_pending: 'border-primary/35 bg-primary/12 text-primary',
}
