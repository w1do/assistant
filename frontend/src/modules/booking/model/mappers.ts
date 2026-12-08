import type {
  Appointment,
  AppointmentDetail,
  AppointmentEvent,
  AppointmentEventActor,
  AppointmentEventKind,
  AppointmentStatus,
  AppointmentTimeSlot,
  BookingSettings,
  Slot,
  SlotAppointment,
  SlotSource,
  SlotStatus,
  SlotsResponse,
  TimeRange,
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
  pending_slot: AppointmentSlotDto | null
  comment: string | null
  created_at: string
  updated_at: string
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
  pending_reminder_minutes: number
  client_reminder_enabled: boolean
  client_reminder_hours: number
  auto_release_enabled: boolean
}

const SLOT_STATUSES: readonly SlotStatus[] = ['free', 'pending', 'busy', 'closed']
const SLOT_SOURCES: readonly SlotSource[] = ['grid', 'manual']
const APPOINTMENT_STATUSES: readonly AppointmentStatus[] = [
  'pending',
  'confirmed',
  'declined',
  'cancelled',
  'completed',
  'reschedule_pending',
]
const EVENT_KINDS: readonly AppointmentEventKind[] = [
  'created',
  'confirmed',
  'declined',
  'cancelled',
  'reschedule_requested',
  'reschedule_confirmed',
  'reschedule_declined',
  'released',
  'completed',
  'reminder_admin',
  'reminder_client',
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
    : 'pending'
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

export function mapAppointment(dto: AppointmentDto): Appointment {
  return {
    id: dto.id,
    status: mapAppointmentStatus(dto.status),
    clientName: dto.client_name ?? '',
    clientContact: dto.client_contact ?? '',
    clientChannel: dto.client_channel ?? '',
    slot: mapAppointmentSlot(dto.slot),
    pendingSlot: dto.pending_slot ? mapAppointmentSlot(dto.pending_slot) : null,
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
    pendingReminderMinutes: dto.pending_reminder_minutes,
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
    pending_reminder_minutes: settings.pendingReminderMinutes,
    client_reminder_enabled: settings.clientReminderEnabled,
    client_reminder_hours: settings.clientReminderHours,
    auto_release_enabled: settings.autoReleaseEnabled,
  }
}
