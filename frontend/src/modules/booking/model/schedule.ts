import { z } from 'zod'

import type { BookingSettings } from './types'

/** Запасной список, если движок не поддерживает Intl.supportedValuesOf. */
export const FALLBACK_TIMEZONES: readonly string[] = [
  'UTC',
  'Europe/Moscow',
  'Europe/Kaliningrad',
  'Europe/Samara',
  'Asia/Yekaterinburg',
  'Asia/Omsk',
  'Asia/Novosibirsk',
  'Asia/Krasnoyarsk',
  'Asia/Irkutsk',
  'Asia/Yakutsk',
  'Asia/Vladivostok',
  'Asia/Magadan',
  'Asia/Kamchatka',
  'Europe/Kyiv',
  'Europe/Minsk',
  'Asia/Almaty',
  'Asia/Tbilisi',
  'Asia/Yerevan',
  'Asia/Baku',
  'Asia/Tashkent',
  'Asia/Bishkek',
  'Asia/Dubai',
  'Europe/Istanbul',
  'Europe/Berlin',
  'Europe/London',
  'America/New_York',
  'America/Los_Angeles',
  'Asia/Tokyo',
]

/** Список часовых поясов из браузера с фоллбэком на статический список. */
export function listTimezones(): string[] {
  try {
    if (typeof Intl.supportedValuesOf === 'function') {
      const zones = Intl.supportedValuesOf('timeZone')
      if (zones.length > 0) {
        return zones
      }
    }
  } catch {
    // Старый движок без Intl.supportedValuesOf: работает статический список.
  }

  return [...FALLBACK_TIMEZONES]
}

/** Часовой пояс браузера: с него начинается календарь до загрузки настроек. */
export function browserTimezone(): string {
  return Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC'
}

export interface ScheduleErrors {
  workDays?: string
  workStart?: string
  workEnd?: string
  breaks?: string
  slotDurationMinutes?: string
  horizonDays?: string
  prepaymentAmount?: string
  paymentDetails?: string
  paymentRecipient?: string
  paymentHoldMinutes?: string
  receiptMaxAttempts?: string
  clientReminderHours?: string
}

const MIN_SLOT_MINUTES = 5
const MAX_SLOT_MINUTES = 480
const MAX_HORIZON_DAYS = 62
const MAX_CLIENT_REMINDER_HOURS = 168
export const MIN_PAYMENT_HOLD_MINUTES = 10
export const MAX_PAYMENT_HOLD_MINUTES = 180
export const MIN_RECEIPT_ATTEMPTS = 1
export const MAX_RECEIPT_ATTEMPTS = 10
export const MAX_PAYMENT_DETAILS_LENGTH = 1000
export const MAX_PAYMENT_RECIPIENT_LENGTH = 200

const SLOT_DURATION_MESSAGE = `Длительность слота — от ${MIN_SLOT_MINUTES} до ${MAX_SLOT_MINUTES} минут`
const HORIZON_MESSAGE = `Горизонт — от 1 до ${MAX_HORIZON_DAYS} дней`
const CLIENT_REMINDER_MESSAGE = `Напоминание клиенту — от 1 до ${MAX_CLIENT_REMINDER_HOURS} часов`
const PAYMENT_HOLD_MESSAGE = `Срок оплаты — от ${MIN_PAYMENT_HOLD_MINUTES} до ${MAX_PAYMENT_HOLD_MINUTES} минут`
const RECEIPT_ATTEMPTS_MESSAGE = `Попыток с чеком — от ${MIN_RECEIPT_ATTEMPTS} до ${MAX_RECEIPT_ATTEMPTS}`

/** Число в диапазоне; пустое поле приходит как NaN и тоже не проходит проверку. */
function numberInRange(min: number, max: number, message: string) {
  return z
    .union([z.number(), z.nan()])
    .refine((value) => Number.isFinite(value) && value >= min && value <= max, message)
}

/** Правила графика и предоплаты: те же ограничения, что у сервера. */
export const bookingSettingsSchema = z
  .object({
    workDays: z.array(z.number()).min(1, 'Выберите хотя бы один рабочий день'),
    workStart: z.string(),
    workEnd: z.string(),
    breaks: z.array(z.object({ start: z.string(), end: z.string() })),
    slotDurationMinutes: numberInRange(MIN_SLOT_MINUTES, MAX_SLOT_MINUTES, SLOT_DURATION_MESSAGE),
    horizonDays: numberInRange(1, MAX_HORIZON_DAYS, HORIZON_MESSAGE),
    prepaymentEnabled: z.boolean(),
    prepaymentAmount: numberInRange(
      0,
      Number.MAX_SAFE_INTEGER,
      'Сумма предоплаты — 0 рублей или больше',
    ),
    paymentDetails: z
      .string()
      .max(
        MAX_PAYMENT_DETAILS_LENGTH,
        `Реквизиты — не длиннее ${MAX_PAYMENT_DETAILS_LENGTH} знаков`,
      ),
    paymentRecipient: z
      .string()
      .max(
        MAX_PAYMENT_RECIPIENT_LENGTH,
        `Получатель — не длиннее ${MAX_PAYMENT_RECIPIENT_LENGTH} знаков`,
      ),
    paymentHoldMinutes: numberInRange(
      MIN_PAYMENT_HOLD_MINUTES,
      MAX_PAYMENT_HOLD_MINUTES,
      PAYMENT_HOLD_MESSAGE,
    ),
    receiptMaxAttempts: numberInRange(
      MIN_RECEIPT_ATTEMPTS,
      MAX_RECEIPT_ATTEMPTS,
      RECEIPT_ATTEMPTS_MESSAGE,
    ),
    clientReminderEnabled: z.boolean(),
    clientReminderHours: z.union([z.number(), z.nan()]),
  })
  .superRefine((settings, ctx) => {
    if (settings.workStart >= settings.workEnd) {
      ctx.addIssue({
        code: 'custom',
        path: ['workEnd'],
        message: 'Конец дня должен быть позже начала',
      })
    }

    if (settings.breaks.some((item) => item.start >= item.end)) {
      ctx.addIssue({
        code: 'custom',
        path: ['breaks'],
        message: 'Начало перерыва должно быть раньше конца',
      })
    } else if (
      settings.breaks.some((item) => item.start < settings.workStart || item.end > settings.workEnd)
    ) {
      ctx.addIssue({
        code: 'custom',
        path: ['breaks'],
        message: 'Перерыв должен быть внутри рабочего дня',
      })
    }

    if (settings.prepaymentEnabled && !(settings.prepaymentAmount > 0)) {
      ctx.addIssue({
        code: 'custom',
        path: ['prepaymentAmount'],
        message: 'Предоплата включена: укажите сумму больше нуля',
      })
    }

    if (settings.prepaymentEnabled && !settings.paymentRecipient.trim()) {
      ctx.addIssue({
        code: 'custom',
        path: ['paymentRecipient'],
        message: 'Укажите получателя платежа',
      })
    }

    if (
      settings.clientReminderEnabled &&
      !(
        Number.isFinite(settings.clientReminderHours) &&
        settings.clientReminderHours >= 1 &&
        settings.clientReminderHours <= MAX_CLIENT_REMINDER_HOURS
      )
    ) {
      ctx.addIssue({
        code: 'custom',
        path: ['clientReminderHours'],
        message: CLIENT_REMINDER_MESSAGE,
      })
    }
  })

const SCHEDULE_ERROR_FIELDS: readonly (keyof ScheduleErrors)[] = [
  'workDays',
  'workStart',
  'workEnd',
  'breaks',
  'slotDurationMinutes',
  'horizonDays',
  'prepaymentAmount',
  'paymentDetails',
  'paymentRecipient',
  'paymentHoldMinutes',
  'receiptMaxAttempts',
  'clientReminderHours',
]

/** Проверка графика перед сохранением: возвращает первую ошибку по каждому полю. */
export function validateBookingSchedule(settings: BookingSettings): ScheduleErrors {
  const parsed = bookingSettingsSchema.safeParse(settings)
  if (parsed.success) {
    return {}
  }

  const errors: ScheduleErrors = {}
  for (const field of SCHEDULE_ERROR_FIELDS) {
    const issue = parsed.error.issues.find((item) => item.path[0] === field)
    if (issue) {
      errors[field] = issue.message
    }
  }

  return errors
}

export function hasScheduleErrors(errors: ScheduleErrors): boolean {
  return Object.keys(errors).length > 0
}
