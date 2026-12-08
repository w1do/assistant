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
  pendingReminderMinutes?: string
  clientReminderHours?: string
}

const MIN_SLOT_MINUTES = 5
const MAX_SLOT_MINUTES = 480
const MAX_HORIZON_DAYS = 62
const MAX_CLIENT_REMINDER_HOURS = 168

/** Проверка графика перед сохранением: те же ограничения, что у сервера. */
export function validateBookingSchedule(settings: BookingSettings): ScheduleErrors {
  const errors: ScheduleErrors = {}

  if (settings.workDays.length === 0) {
    errors.workDays = 'Выберите хотя бы один рабочий день'
  }

  if (settings.workStart >= settings.workEnd) {
    errors.workEnd = 'Конец дня должен быть позже начала'
  }

  const duration = settings.slotDurationMinutes
  if (!Number.isFinite(duration) || duration < MIN_SLOT_MINUTES || duration > MAX_SLOT_MINUTES) {
    errors.slotDurationMinutes = `Длительность слота — от ${MIN_SLOT_MINUTES} до ${MAX_SLOT_MINUTES} минут`
  }

  const horizon = settings.horizonDays
  if (!Number.isFinite(horizon) || horizon < 1 || horizon > MAX_HORIZON_DAYS) {
    errors.horizonDays = `Горизонт — от 1 до ${MAX_HORIZON_DAYS} дней`
  }

  const reminder = settings.pendingReminderMinutes
  if (!Number.isFinite(reminder) || reminder < 0) {
    errors.pendingReminderMinutes = 'Напоминание админу — 0 минут или больше'
  }

  if (settings.clientReminderEnabled) {
    const hours = settings.clientReminderHours
    if (!Number.isFinite(hours) || hours < 1 || hours > MAX_CLIENT_REMINDER_HOURS) {
      errors.clientReminderHours = `Напоминание клиенту — от 1 до ${MAX_CLIENT_REMINDER_HOURS} часов`
    }
  }

  if (settings.breaks.some((item) => item.start >= item.end)) {
    errors.breaks = 'Начало перерыва должно быть раньше конца'
  } else if (
    settings.breaks.some((item) => item.start < settings.workStart || item.end > settings.workEnd)
  ) {
    errors.breaks = 'Перерыв должен быть внутри рабочего дня'
  }

  return errors
}

export function hasScheduleErrors(errors: ScheduleErrors): boolean {
  return Object.keys(errors).length > 0
}
