/** Ключ модуля в API ядра и в реестре фронтенд-частей. */
export const BOOKING_MODULE_KEY = 'booking'

/** Статус слота в календаре ассистента. */
export type SlotStatus = 'free' | 'pending' | 'busy' | 'closed'

/** Откуда взялся слот: сетка по расписанию или добавлен вручную. */
export type SlotSource = 'grid' | 'manual'

export type AppointmentStatus =
  'pending' | 'confirmed' | 'declined' | 'cancelled' | 'completed' | 'reschedule_pending'

export type AppointmentEventKind =
  | 'created'
  | 'confirmed'
  | 'declined'
  | 'cancelled'
  | 'reschedule_requested'
  | 'reschedule_confirmed'
  | 'reschedule_declined'
  | 'released'
  | 'completed'
  | 'reminder_admin'
  | 'reminder_client'

export type AppointmentEventActor = 'admin' | 'client' | 'system'

/** Заявка в ячейке слота: клиент и контакт видны прямо в календаре. */
export interface SlotAppointment {
  id: string
  status: AppointmentStatus
  clientName: string
  clientContact: string
  clientChannel: string
}

export interface Slot {
  id: string
  startsAt: string
  endsAt: string
  status: SlotStatus
  source: SlotSource
  appointment: SlotAppointment | null
}

export interface AppointmentTimeSlot {
  id: string
  startsAt: string
  endsAt: string
}

export interface Appointment {
  id: string
  status: AppointmentStatus
  clientName: string
  clientContact: string
  clientChannel: string
  slot: AppointmentTimeSlot
  /** Новый слот запрошенного переноса; у остальных статусов — null. */
  pendingSlot: AppointmentTimeSlot | null
  comment: string
  createdAt: string
  updatedAt: string
}

export interface AppointmentEvent {
  id: string
  kind: AppointmentEventKind
  actor: AppointmentEventActor
  actorUserId: string | null
  payload: unknown
  createdAt: string
}

export interface AppointmentDetail extends Appointment {
  events: AppointmentEvent[]
}

export interface SlotsResponse {
  timezone: string
  items: Slot[]
}

export interface TimeRange {
  start: string
  end: string
}

/** График ассистента: рабочие дни, часы, шаг слота и напоминания. */
export interface BookingSettings {
  timezone: string
  slotDurationMinutes: number
  /** Рабочие дни: пн=0 … вс=6. */
  workDays: number[]
  workStart: string
  workEnd: string
  breaks: TimeRange[]
  horizonDays: number
  pendingReminderMinutes: number
  clientReminderEnabled: boolean
  clientReminderHours: number
  /** Автоосвобождение слота по времени окончания; закрытые вручную слоты не трогает. */
  autoReleaseEnabled: boolean
}

export const slotStatusLabels: Record<SlotStatus, string> = {
  free: 'Свободен',
  pending: 'На подтверждении',
  busy: 'Занят',
  closed: 'Закрыт',
}

export const appointmentStatusLabels: Record<AppointmentStatus, string> = {
  pending: 'Ожидает подтверждения',
  confirmed: 'Подтверждена',
  declined: 'Отклонена',
  cancelled: 'Отменена',
  completed: 'Завершена',
  reschedule_pending: 'Запрошен перенос',
}

export const appointmentEventLabels: Record<AppointmentEventKind, string> = {
  created: 'Создана',
  confirmed: 'Подтверждена',
  declined: 'Отклонена',
  cancelled: 'Отменена',
  reschedule_requested: 'Запрошен перенос',
  reschedule_confirmed: 'Перенос подтверждён',
  reschedule_declined: 'Перенос отклонён',
  released: 'Слот освобождён',
  completed: 'Запись завершена',
  reminder_admin: 'Напоминание администратору',
  reminder_client: 'Напоминание клиенту',
}

export const appointmentActorLabels: Record<AppointmentEventActor, string> = {
  admin: 'Администратор',
  client: 'Клиент',
  system: 'Система',
}

/** Названия каналов, из которых пришла заявка. Неизвестный канал показывается как есть. */
const channelLabels: Record<string, string> = {
  telegram: 'Telegram',
  api: 'API',
  avito: 'Avito',
  max: 'MAX',
  manual: 'Вручную',
  test: 'Тест',
}

export function channelLabel(channel: string): string {
  return channelLabels[channel] ?? channel
}

/** Подписи дней недели: индекс совпадает с work_days (пн=0 … вс=6). */
export const weekdayShortLabels: readonly string[] = ['Пн', 'Вт', 'Ср', 'Чт', 'Пт', 'Сб', 'Вс']

export const weekdayFullLabels: readonly string[] = [
  'Понедельник',
  'Вторник',
  'Среда',
  'Четверг',
  'Пятница',
  'Суббота',
  'Воскресенье',
]

/** Заявка ждёт решения администратора. */
export function isAppointmentPending(status: AppointmentStatus): boolean {
  return status === 'pending' || status === 'reschedule_pending'
}
