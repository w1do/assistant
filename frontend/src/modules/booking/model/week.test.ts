import { describe, expect, it } from 'vitest'

import type { Slot } from './types'
import {
  addDays,
  buildWeekGrid,
  cellKey,
  dayLabel,
  formatDateTimeInZone,
  formatSlotRange,
  fromDateTimeInZone,
  startOfWeek,
  toDateKey,
  toTimeKey,
  todayDateKey,
  weekDayKeys,
} from './week'

function slot(id: string, startsAt: string, status: Slot['status'] = 'free'): Slot {
  const end = new Date(new Date(startsAt).getTime() + 60 * 60 * 1000).toISOString()

  return {
    id,
    startsAt,
    endsAt: end,
    status,
    source: 'grid',
    appointment: null,
  }
}

describe('сетка недели слотов', () => {
  it('начинает неделю с понедельника и разбивает её на семь дней', () => {
    expect(startOfWeek('2026-03-09')).toBe('2026-03-09')
    expect(startOfWeek('2026-03-15')).toBe('2026-03-09')
    expect(startOfWeek('2026-03-11')).toBe('2026-03-09')
    expect(weekDayKeys('2026-03-09')).toEqual([
      '2026-03-09',
      '2026-03-10',
      '2026-03-11',
      '2026-03-12',
      '2026-03-13',
      '2026-03-14',
      '2026-03-15',
    ])
    expect(addDays('2026-03-31', 1)).toBe('2026-04-01')
    expect(addDays('2026-01-01', -1)).toBe('2025-12-31')
  })

  it('раскладывает слоты по дням и временам в часовом поясе ассистента', () => {
    const grid = buildWeekGrid(
      [
        slot('s1', '2026-03-09T07:00:00.000Z'),
        slot('s2', '2026-03-09T09:30:00.000Z', 'pending'),
        slot('s3', '2026-03-11T07:00:00.000Z', 'busy'),
      ],
      'Europe/Moscow',
      '2026-03-09',
    )

    expect(grid.timezone).toBe('Europe/Moscow')
    expect(grid.days.map((day) => day.weekday)).toEqual(['Пн', 'Вт', 'Ср', 'Чт', 'Пт', 'Сб', 'Вс'])
    expect(grid.times).toEqual(['10:00', '12:30'])
    expect(grid.cells.get(cellKey('2026-03-09', '10:00'))?.map((item) => item.id)).toEqual(['s1'])
    expect(grid.cells.get(cellKey('2026-03-09', '12:30'))?.[0]?.status).toBe('pending')
    expect(grid.cells.get(cellKey('2026-03-11', '10:00'))?.[0]?.status).toBe('busy')
    expect(grid.cells.get(cellKey('2026-03-10', '10:00'))).toBeUndefined()
  })

  it('переносит слот в следующий день, когда в поясе ассистента уже полночь', () => {
    const startsAt = '2026-03-09T21:30:00.000Z'
    const utc = buildWeekGrid([slot('s1', startsAt)], 'UTC', '2026-03-09')
    const moscow = buildWeekGrid([slot('s1', startsAt)], 'Europe/Moscow', '2026-03-09')

    expect(utc.times).toEqual(['21:30'])
    expect(utc.cells.has(cellKey('2026-03-09', '21:30'))).toBe(true)

    expect(moscow.times).toEqual(['00:30'])
    expect(moscow.cells.has(cellKey('2026-03-10', '00:30'))).toBe(true)
    expect(moscow.cells.has(cellKey('2026-03-09', '00:30'))).toBe(false)
  })

  it('пропускает слоты вне выбранной недели', () => {
    const grid = buildWeekGrid(
      [slot('before', '2026-03-08T07:00:00.000Z'), slot('after', '2026-03-16T07:00:00.000Z')],
      'UTC',
      '2026-03-09',
    )

    expect(grid.times).toEqual([])
    expect(grid.cells.size).toBe(0)
  })

  it('собирает местное время дня в UTC-момент и обратно', () => {
    const instant = fromDateTimeInZone('2026-03-10', '09:00', 'Europe/Moscow')

    expect(instant.toISOString()).toBe('2026-03-10T06:00:00.000Z')
    expect(toTimeKey(instant, 'Europe/Moscow')).toBe('09:00')
    expect(toDateKey(instant, 'UTC')).toBe('2026-03-10')
    expect(todayDateKey('UTC', instant)).toBe('2026-03-10')
    expect(dayLabel('2026-03-10')).toBe('10 мар.')
    expect(
      formatSlotRange('2026-03-10T06:00:00.000Z', '2026-03-10T07:00:00.000Z', 'Europe/Moscow'),
    ).toBe('10 мар., 09:00–10:00')
    expect(formatDateTimeInZone('2026-03-01T08:00:00.000Z', 'Europe/Moscow')).toBe(
      '1 мар. 2026 г., 11:00',
    )
  })
})
