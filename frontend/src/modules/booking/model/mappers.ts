import {
  DEFAULT_PAYMENT_HOLD_MINUTES,
  DEFAULT_RECEIPT_ATTEMPTS,
  type Appointment,
  type AppointmentDetail,
  type AppointmentEvent,
  type AppointmentEventActor,
  type AppointmentEventKind,
  type AppointmentStatus,
  type AppointmentTimeSlot,
  type BookingSettings,
  type ReceiptCheck,
  type Slot,
  type SlotAppointment,
  type SlotSource,
  type SlotStatus,
  type SlotsResponse,
  type TimeRange,
} from './types'

export interface SlotAppointmentDto {
  id: string
  status: string
  client_name: string
  client_contact: string | null
  client_channel: string
}

export interface SlotDto {
  id: string
  starts_at: string
  ends_at: string
  status: string
  source: string
  appointment: SlotAppointmentDto | null
}

export interface SlotsDto {
  timezone: string
  items: SlotDto[] | null
}

export interface AppointmentSlotDto {
  id: string
  starts_at: string
  ends_at: string
}

export interface AppointmentDto {
  id: string
  status: string
  client_name: string
  client_contact: string | null
  client_channel: string
  slot: AppointmentSlotDto
  amount: number | null
  payment_deadline: string | null
  paid_at: string | null
  receipt_attempts: number | null
  receipt_review: boolean | null
  receipt_check: ReceiptCheckDto | null
  comment: string | null
  created_at: string
  updated_at: string
}

export interface ReceiptCheckDto {
  verdict: string
  reason: string | null
  amount: number | null
  recipient: string | null
  paid_at: string | null
  checked_at: string
}

export interface AppointmentEventDto {
  id: string
  kind: string
  actor: string
  actor_user_id: string | null
  payload: unknown
  created_at: string
}

export interface AppointmentDetailDto extends AppointmentDto {
  events: AppointmentEventDto[] | null
}

export interface AppointmentsDto {
  items: AppointmentDto[] | null
}

export interface BookingSettingsDto {
  timezone: string
  slot_duration_minutes: number
  work_days: number[] | null
  work_start: string
  work_end: string
  breaks: TimeRange[] | null
  horizon_days: number
  prepayment_enabled: boolean
  prepayment_amount: number
  payment_details: string
  payment_recipient: string
  payment_hold_minutes: number
  receipt_max_attempts: number
  client_reminder_enabled: boolean
  client_reminder_hours: number
  auto_release_enabled: boolean
}

const SLOT_STATUSES: readonly SlotStatus[] = ['free', 'held', 'busy', 'closed']
const SLOT_SOURCES: readonly SlotSource[] = ['grid', 'manual']
const APPOINTMENT_STATUSES: readonly AppointmentStatus[] = [
  'awaiting_payment',
  'booked',
  'completed',
  'cancelled',
  'expired',
]
const EVENT_KINDS: readonly AppointmentEventKind[] = [
  'created',
  'receipt_received',
  'receipt_rejected',
  'receipt_needs_review',
  'receipt_accepted_manually',
  'paid',
  'rescheduled',
  'cancelled',
  'expired',
  'released',
  'reminder_client',
  'completed',
]
const EVENT_ACTORS: readonly AppointmentEventActor[] = ['admin', 'client', 'system']

export function mapSlotStatus(value: string): SlotStatus {
  return SLOT_STATUSES.includes(value as SlotStatus) ? (value as SlotStatus) : 'free'
}

export function mapSlotSource(value: string): SlotSource {
  return SLOT_SOURCES.includes(value as SlotSource) ? (value as SlotSource) : 'grid'
}

export function mapAppointmentStatus(value: string): AppointmentStatus {
  return APPOINTMENT_STATUSES.includes(value as AppointmentStatus)
    ? (value as AppointmentStatus)
    : 'booked'
}

function mapEventKind(value: string): AppointmentEventKind {
  return EVENT_KINDS.includes(value as AppointmentEventKind)
    ? (value as AppointmentEventKind)
    : 'created'
}

function mapEventActor(value: string): AppointmentEventActor {
  return EVENT_ACTORS.includes(value as AppointmentEventActor)
    ? (value as AppointmentEventActor)
    : 'system'
}

function mapSlotAppointment(dto: SlotAppointmentDto | null): SlotAppointment | null {
  if (!dto) {
    return null
  }

  return {
    id: dto.id,
    status: mapAppointmentStatus(dto.status),
    clientName: dto.client_name ?? '',
    clientContact: dto.client_contact ?? '',
    clientChannel: dto.client_channel ?? '',
  }
}

export function mapSlot(dto: SlotDto): Slot {
  return {
    id: dto.id,
    startsAt: dto.starts_at,
    endsAt: dto.ends_at,
    status: mapSlotStatus(dto.status),
    source: mapSlotSource(dto.source),
    appointment: mapSlotAppointment(dto.appointment),
  }
}

export function mapSlotsResponse(dto: SlotsDto): SlotsResponse {
  return {
    timezone: dto.timezone,
    items: (dto.items ?? []).map(mapSlot),
  }
}

function mapAppointmentSlot(dto: AppointmentSlotDto): AppointmentTimeSlot {
  return { id: dto.id, startsAt: dto.starts_at, endsAt: dto.ends_at }
}

function mapReceiptCheck(dto: ReceiptCheckDto | null): ReceiptCheck | null {
  if (!dto) {
    return null
  }

  return {
    verdict: dto.verdict === 'accepted' ? 'accepted' : 'rejected',
    reason: dto.reason ?? null,
    amount: dto.amount ?? null,
    recipient: dto.recipient ?? null,
    paidAt: dto.paid_at ?? null,
    checkedAt: dto.checked_at,
  }
}

export function mapAppointment(dto: AppointmentDto): Appointment {
  return {
    id: dto.id,
    status: mapAppointmentStatus(dto.status),
    clientName: dto.client_name ?? '',
    clientContact: dto.client_contact ?? '',
    clientChannel: dto.client_channel ?? '',
    slot: mapAppointmentSlot(dto.slot),
    amount: dto.amount ?? null,
    paymentDeadline: dto.payment_deadline ?? null,
    paidAt: dto.paid_at ?? null,
    receiptAttempts: dto.receipt_attempts ?? 0,
    // Поле появилось позже первых версий модуля: без него автопроверка работает как раньше.
    receiptReview: dto.receipt_review ?? false,
    receiptCheck: mapReceiptCheck(dto.receipt_check),
    comment: dto.comment ?? '',
    createdAt: dto.created_at,
    updatedAt: dto.updated_at,
  }
}

export function mapAppointmentEvent(dto: AppointmentEventDto): AppointmentEvent {
  return {
    id: dto.id,
    kind: mapEventKind(dto.kind),
    actor: mapEventActor(dto.actor),
    actorUserId: dto.actor_user_id ?? null,
    payload: dto.payload ?? null,
    createdAt: dto.created_at,
  }
}

export function mapAppointmentDetail(dto: AppointmentDetailDto): AppointmentDetail {
  return {
    ...mapAppointment(dto),
    events: (dto.events ?? []).map(mapAppointmentEvent),
  }
}

export function mapAppointments(dto: AppointmentsDto): Appointment[] {
  return (dto.items ?? []).map(mapAppointment)
}

function mapBreaks(value: TimeRange[] | null): TimeRange[] {
  return (value ?? []).map((item) => ({ start: item.start, end: item.end }))
}

function mapWorkDays(value: number[] | null): number[] {
  return (value ?? []).filter((day) => Number.isInteger(day) && day >= 0 && day <= 6)
}

export function mapBookingSettings(dto: BookingSettingsDto): BookingSettings {
  return {
    timezone: dto.timezone,
    slotDurationMinutes: dto.slot_duration_minutes,
    workDays: mapWorkDays(dto.work_days),
    workStart: dto.work_start,
    workEnd: dto.work_end,
    breaks: mapBreaks(dto.breaks),
    horizonDays: dto.horizon_days,
    prepaymentEnabled: dto.prepayment_enabled ?? false,
    prepaymentAmount: dto.prepayment_amount ?? 0,
    paymentDetails: dto.payment_details ?? '',
    paymentRecipient: dto.payment_recipient ?? '',
    paymentHoldMinutes: dto.payment_hold_minutes ?? DEFAULT_PAYMENT_HOLD_MINUTES,
    receiptMaxAttempts: dto.receipt_max_attempts ?? DEFAULT_RECEIPT_ATTEMPTS,
    clientReminderEnabled: dto.client_reminder_enabled,
    clientReminderHours: dto.client_reminder_hours,
    // Поле появилось позже первых версий модуля: без него автоосвобождение включено.
    autoReleaseEnabled: dto.auto_release_enabled ?? true,
  }
}

export function toBookingSettingsDto(settings: BookingSettings): BookingSettingsDto {
  return {
    timezone: settings.timezone,
    slot_duration_minutes: settings.slotDurationMinutes,
    work_days: [...settings.workDays].sort((left, right) => left - right),
    work_start: settings.workStart,
    work_end: settings.workEnd,
    breaks: settings.breaks.map((item) => ({ start: item.start, end: item.end })),
    horizon_days: settings.horizonDays,
    prepayment_enabled: settings.prepaymentEnabled,
    prepayment_amount: settings.prepaymentAmount,
    payment_details: settings.paymentDetails.trim(),
    payment_recipient: settings.paymentRecipient.trim(),
    payment_hold_minutes: settings.paymentHoldMinutes,
    receipt_max_attempts: settings.receiptMaxAttempts,
    client_reminder_enabled: settings.clientReminderEnabled,
    client_reminder_hours: settings.clientReminderHours,
    auto_release_enabled: settings.autoReleaseEnabled,
  }
}
