/** Ключ модуля в API ядра и в реестре фронтенд-частей. */
export const BOOKING_MODULE_KEY = 'booking'

/** Статус слота в календаре ассистента. */
export type SlotStatus = 'free' | 'held' | 'busy' | 'closed'

/** Откуда взялся слот: сетка по расписанию или добавлен вручную. */
export type SlotSource = 'grid' | 'manual'

export type AppointmentStatus =
  'awaiting_payment' | 'booked' | 'completed' | 'cancelled' | 'expired'

export type AppointmentEventKind =
  | 'created'
  | 'receipt_received'
  | 'receipt_rejected'
  | 'receipt_needs_review'
  | 'receipt_accepted_manually'
  | 'paid'
  | 'rescheduled'
  | 'cancelled'
  | 'expired'
  | 'released'
  | 'reminder_client'
  | 'completed'

export type AppointmentEventActor = 'admin' | 'client' | 'system'

/** Значения по умолчанию для предоплаты: те же, что у сервера. */
export const DEFAULT_PAYMENT_HOLD_MINUTES = 30
export const DEFAULT_RECEIPT_ATTEMPTS = 3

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

/** Результат проверки чека ИИ в боте. */
export interface ReceiptCheck {
  verdict: 'accepted' | 'rejected'
  reason: string | null
  /** Сумма из чека в рублях. */
  amount: number | null
  /** Получатель из чека. */
  recipient: string | null
  paidAt: string | null
  checkedAt: string
}

export interface Appointment {
  id: string
  status: AppointmentStatus
  clientName: string
  clientContact: string
  clientChannel: string
  slot: AppointmentTimeSlot
  /** Сумма предоплаты в рублях; null — запись без предоплаты. */
  amount: number | null
  /** До какого момента ждём оплату и чек. */
  paymentDeadline: string | null
  paidAt: string | null
  /** Сколько раз клиент присылал чек. */
  receiptAttempts: number
  /** Чек не проверен автоматически и ждёт ручного разбора — исключение, не статус. */
  receiptReview: boolean
  receiptCheck: ReceiptCheck | null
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
  /** Предоплата по реквизитам: чек проверяет ИИ в боте. */
  prepaymentEnabled: boolean
  /** Сумма предоплаты в рублях. */
  prepaymentAmount: number
  paymentDetails: string
  paymentRecipient: string
  /** Сколько минут держим слот за клиентом, пока он платит. */
  paymentHoldMinutes: number
  /** Сколько попыток с чеком даём клиенту. */
  receiptMaxAttempts: number
  clientReminderEnabled: boolean
  clientReminderHours: number
  /** Автоосвобождение слота по времени окончания; закрытые вручную слоты не трогает. */
  autoReleaseEnabled: boolean
}

export const slotStatusLabels: Record<SlotStatus, string> = {
  free: 'Свободен',
  held: 'Ждёт оплату',
  busy: 'Занят',
  closed: 'Закрыт',
}

export const appointmentStatusLabels: Record<AppointmentStatus, string> = {
  awaiting_payment: 'Ждёт оплату',
  booked: 'Записан',
  completed: 'Услуга оказана',
  cancelled: 'Отменена',
  expired: 'Время оплаты истекло',
}

export const appointmentEventLabels: Record<AppointmentEventKind, string> = {
  created: 'Создана',
  receipt_received: 'Получен чек',
  receipt_rejected: 'Чек не принят',
  receipt_needs_review: 'Чек на проверке',
  receipt_accepted_manually: 'Чек принят вручную',
  paid: 'Оплата получена',
  rescheduled: 'Перенесена',
  cancelled: 'Отменена',
  expired: 'Время оплаты истекло',
  released: 'Слот освобождён',
  reminder_client: 'Напоминание клиенту',
  completed: 'Услуга оказана',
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

/** Запись можно отменить, пока она не завершилась сама. */
export function canCancelAppointment(status: AppointmentStatus): boolean {
  return status === 'awaiting_payment' || status === 'booked'
}

/** Чек ждёт ручного разбора: принять его может только владелец или админ. */
export function canAcceptReceipt(appointment: Appointment): boolean {
  return appointment.receiptReview && appointment.status === 'awaiting_payment'
}
