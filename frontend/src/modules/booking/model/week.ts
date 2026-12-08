import { weekdayShortLabels, type Slot } from './types'

const RU_DAY_FORMATTER = new Intl.DateTimeFormat('ru-RU', {
  day: 'numeric',
  month: 'short',
  timeZone: 'UTC',
})

const zoneFormatters = new Map<string, Intl.DateTimeFormat>()
const ruDateTimeFormatters = new Map<string, Intl.DateTimeFormat>()

const WEEK_LENGTH = 7
const MS_IN_MINUTE = 60_000

interface ZonedParts {
  year: number
  month: number
  day: number
  hour: number
  minute: number
  second: number
}

function pad(value: number, length = 2): string {
  return String(value).padStart(length, '0')
}

/** Форматтер часовых частей кешируется: Intl.DateTimeFormat создаётся дорого. */
function zonedFormatter(timeZone: string): Intl.DateTimeFormat {
  let formatter = zoneFormatters.get(timeZone)
  if (!formatter) {
    formatter = new Intl.DateTimeFormat('en-US', {
      timeZone,
      hour12: false,
      year: 'numeric',
      month: '2-digit',
      day: '2-digit',
      hour: '2-digit',
      minute: '2-digit',
      second: '2-digit',
    })
    zoneFormatters.set(timeZone, formatter)
  }

  return formatter
}

function zonedParts(value: Date, timeZone: string): ZonedParts {
  const parts = zonedFormatter(timeZone).formatToParts(value)
  const read = (type: Intl.DateTimeFormatPartTypes): number => {
    const part = parts.find((item) => item.type === type)
    return part ? Number(part.value) : 0
  }

  return {
    year: read('year'),
    month: read('month'),
    day: read('day'),
    // В частности en-US с hour12:false отдаёт «24» вместо полуночи.
    hour: read('hour') % 24,
    minute: read('minute'),
    second: read('second'),
  }
}

/** Календарная дата момента в часовом поясе ассистента: YYYY-MM-DD. */
export function toDateKey(value: Date, timeZone: string): string {
  const parts = zonedParts(value, timeZone)
  return `${pad(parts.year, 4)}-${pad(parts.month)}-${pad(parts.day)}`
}

/** Время момента в часовом поясе ассистента: HH:MM. */
export function toTimeKey(value: Date, timeZone: string): string {
  const parts = zonedParts(value, timeZone)
  return `${pad(parts.hour)}:${pad(parts.minute)}`
}

function parseDateKey(dateKey: string): { year: number; month: number; day: number } {
  const [year, month, day] = dateKey.split('-').map(Number)
  return { year, month, day }
}

function dateKeyFromUtc(value: Date): string {
  return `${pad(value.getUTCFullYear(), 4)}-${pad(value.getUTCMonth() + 1)}-${pad(value.getUTCDate())}`
}

/** Сдвиг календарной даты на дни без влияния локального часового пояса браузера. */
export function addDays(dateKey: string, days: number): string {
  const { year, month, day } = parseDateKey(dateKey)
  return dateKeyFromUtc(new Date(Date.UTC(year, month - 1, day + days)))
}

/** Индекс дня недели календарной даты: пн=0 … вс=6. */
export function weekdayIndex(dateKey: string): number {
  const { year, month, day } = parseDateKey(dateKey)
  // getUTCDay(): вс=0 … сб=6, поэтому воскресенье уезжает в конец недели.
  return (new Date(Date.UTC(year, month - 1, day)).getUTCDay() + 6) % 7
}

/** Понедельник недели, в которую входит дата. */
export function startOfWeek(dateKey: string): string {
  return addDays(dateKey, -weekdayIndex(dateKey))
}

/** Семь календарных дат недели начиная с понедельника. */
export function weekDayKeys(weekStart: string): string[] {
  return Array.from({ length: WEEK_LENGTH }, (_, index) => addDays(weekStart, index))
}

/** Подпись календарной даты: «9 мар.». */
export function dayLabel(dateKey: string): string {
  const { year, month, day } = parseDateKey(dateKey)
  return RU_DAY_FORMATTER.format(new Date(Date.UTC(year, month - 1, day)))
}

/** Текущая календарная дата в часовом поясе ассистента. */
export function todayDateKey(timeZone: string, now: Date = new Date()): string {
  return toDateKey(now, timeZone)
}

function zoneOffsetMs(instant: Date, timeZone: string): number {
  const parts = zonedParts(instant, timeZone)
  const wallClock = Date.UTC(
    parts.year,
    parts.month - 1,
    parts.day,
    parts.hour,
    parts.minute,
    parts.second,
  )
  const instantSecond = Math.floor(instant.getTime() / 1000) * 1000

  return wallClock - instantSecond
}

/**
 * UTC-момент по местным дате и времени в часовом поясе ассистента.
 * Два прохода учитывают переход на летнее время: смещение берётся у итогового момента.
 */
export function fromDateTimeInZone(dateKey: string, timeKey: string, timeZone: string): Date {
  const { year, month, day } = parseDateKey(dateKey)
  const [hours = 0, minutes = 0] = timeKey.split(':').map(Number)
  const naive = Date.UTC(year, month - 1, day, hours, minutes)
  const firstGuess = naive - zoneOffsetMs(new Date(naive), timeZone)
  const corrected = naive - zoneOffsetMs(new Date(firstGuess), timeZone)

  return new Date(corrected)
}

export function addMinutes(value: Date, minutes: number): Date {
  return new Date(value.getTime() + minutes * MS_IN_MINUTE)
}

export interface WeekGridDay {
  /** Календарная дата дня в часовом поясе ассистента. */
  key: string
  weekday: string
  label: string
}

export interface WeekGrid {
  timezone: string
  days: WeekGridDay[]
  /** Уникальные времена начала слотов недели, по возрастанию. */
  times: string[]
  /** Слоты по ячейке «дата|время»: в одну ячейку может попасть несколько вручную добавленных. */
  cells: Map<string, Slot[]>
}

export function cellKey(day: string, time: string): string {
  return `${day}|${time}`
}

const dayLabelsCache = new Map<string, string>()

function cachedDayLabel(dateKey: string): string {
  let label = dayLabelsCache.get(dateKey)
  if (label === undefined) {
    label = dayLabel(dateKey)
    dayLabelsCache.set(dateKey, label)
  }

  return label
}

/**
 * Сетка недели: колонки — дни, строки — времена слотов в часовом поясе ассистента.
 * Слот, начавшийся в другой день по UTC, попадает в свой день местного времени.
 */
export function buildWeekGrid(
  slots: readonly Slot[],
  timezone: string,
  weekStart: string,
): WeekGrid {
  const days: WeekGridDay[] = weekDayKeys(weekStart).map((key) => ({
    key,
    weekday: weekdayDateKeyLabel(key),
    label: cachedDayLabel(key),
  }))
  const dayKeys = new Set(days.map((day) => day.key))
  const cells = new Map<string, Slot[]>()
  const times = new Set<string>()

  for (const slot of slots) {
    const startsAt = new Date(slot.startsAt)
    if (Number.isNaN(startsAt.getTime())) {
      continue
    }

    const day = toDateKey(startsAt, timezone)
    if (!dayKeys.has(day)) {
      continue
    }

    const time = toTimeKey(startsAt, timezone)
    times.add(time)

    const key = cellKey(day, time)
    const bucket = cells.get(key)
    if (bucket) {
      bucket.push(slot)
    } else {
      cells.set(key, [slot])
    }
  }

  for (const bucket of cells.values()) {
    bucket.sort((left, right) => left.startsAt.localeCompare(right.startsAt))
  }

  return { timezone, days, times: [...times].sort(), cells }
}

/** Подпись дня недели календарной даты: «Пн». */
export function weekdayDateKeyLabel(dateKey: string): string {
  return weekdayShortLabels[weekdayIndex(dateKey)] ?? ''
}

/** Диапазон слота в часовом поясе ассистента: «9 мар., 10:00–11:00». */
export function formatSlotRange(startsAt: string, endsAt: string, timezone: string): string {
  const start = new Date(startsAt)
  const end = new Date(endsAt)
  if (Number.isNaN(start.getTime()) || Number.isNaN(end.getTime())) {
    return '—'
  }

  return `${cachedDayLabel(toDateKey(start, timezone))}, ${toTimeKey(start, timezone)}–${toTimeKey(end, timezone)}`
}

/** Дата и время момента в часовом поясе ассистента: «1 мар. 2026 г., 11:00». */
export function formatDateTimeInZone(value: string, timezone: string): string {
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) {
    return '—'
  }

  let formatter = ruDateTimeFormatters.get(timezone)
  if (!formatter) {
    formatter = new Intl.DateTimeFormat('ru-RU', {
      day: 'numeric',
      month: 'short',
      year: 'numeric',
      hour: '2-digit',
      minute: '2-digit',
      timeZone: timezone,
    })
    ruDateTimeFormatters.set(timezone, formatter)
  }

  return formatter.format(date)
}
