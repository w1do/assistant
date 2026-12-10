import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, within } from '@testing-library/react'
import { http, HttpResponse } from 'msw'
import { setupServer } from 'msw/node'
import { afterAll, afterEach, beforeAll, describe, expect, it } from 'vitest'

import { browserTimezone } from '../model/schedule'
import { addMinutes, fromDateTimeInZone, todayDateKey } from '../model/week'
import { BookingTab } from './booking-tab'
import { slotStatusStyles } from './status-styles'

const API = 'http://localhost:8000/api/v1'
const MODULE = `${API}/workspaces/w1/assistants/a1/modules/booking`
const TZ = 'Europe/Moscow'

const server = setupServer()

beforeAll(() => server.listen())
afterEach(() => server.resetHandlers())
afterAll(() => server.close())

const TODAY = todayDateKey(browserTimezone())

/** Идентификаторы в контракте модуля — UUID: строки вида `s-free` backend отверг бы. */
const FREE_SLOT_ID = '2c1f5a6e-1111-4a2b-9c3d-000000000001'
const HELD_SLOT_ID = '2c1f5a6e-1111-4a2b-9c3d-000000000002'
const BUSY_SLOT_ID = '2c1f5a6e-1111-4a2b-9c3d-000000000003'
const CLOSED_SLOT_ID = '2c1f5a6e-1111-4a2b-9c3d-000000000004'
const APPOINTMENT_ID = '9b7d0f42-2222-4c3e-8a1b-000000000001'
const BOOKED_APPOINTMENT_ID = '9b7d0f42-2222-4c3e-8a1b-000000000002'

function at(time: string): string {
  return fromDateTimeInZone(TODAY, time, TZ).toISOString()
}

/** Слот по графику: шаг 60 минут, как у настроек по умолчанию. */
function slotEndsAt(time: string): string {
  return addMinutes(fromDateTimeInZone(TODAY, time, TZ), 60).toISOString()
}

function slotDto(
  id: string,
  time: string,
  status: string,
  appointment: Record<string, unknown> | null = null,
) {
  return {
    id,
    starts_at: at(time),
    ends_at: slotEndsAt(time),
    status,
    source: 'grid',
    appointment,
  }
}

const SLOTS = {
  timezone: TZ,
  items: [
    slotDto(FREE_SLOT_ID, '10:00', 'free'),
    slotDto(HELD_SLOT_ID, '12:00', 'held', {
      id: APPOINTMENT_ID,
      status: 'awaiting_payment',
      client_name: 'Анна',
      client_contact: '+7 999 000-00-00',
      client_channel: 'telegram',
    }),
    slotDto(BUSY_SLOT_ID, '14:00', 'busy', {
      id: BOOKED_APPOINTMENT_ID,
      status: 'booked',
      client_name: 'Игорь',
      client_contact: '+7 999 111-11-11',
      client_channel: 'api',
    }),
    slotDto(CLOSED_SLOT_ID, '16:00', 'closed'),
  ],
}

const APPOINTMENTS = {
  items: [
    {
      id: APPOINTMENT_ID,
      status: 'awaiting_payment',
      client_name: 'Анна',
      client_contact: '+7 999 000-00-00',
      client_channel: 'telegram',
      slot: { id: HELD_SLOT_ID, starts_at: at('12:00'), ends_at: slotEndsAt('12:00') },
      amount: 1500,
      payment_deadline: at('13:00'),
      paid_at: null,
      receipt_attempts: 0,
      receipt_check: null,
      comment: 'Хочу короткую стрижку',
      created_at: '2026-03-01T08:00:00.000Z',
      updated_at: '2026-03-01T08:00:00.000Z',
    },
  ],
}

const SETTINGS = {
  timezone: TZ,
  slot_duration_minutes: 60,
  work_days: [0, 1, 2, 3, 4],
  work_start: '09:00',
  work_end: '18:00',
  breaks: [],
  horizon_days: 14,
  prepayment_enabled: true,
  prepayment_amount: 1500,
  payment_details: 'Сбербанк, телефон +7 999 000-00-00',
  payment_recipient: 'Иванова Анна Петровна',
  payment_hold_minutes: 30,
  receipt_max_attempts: 3,
  client_reminder_enabled: true,
  client_reminder_hours: 2,
  auto_release_enabled: true,
}

function mockApi() {
  server.use(
    http.get(`${MODULE}/slots`, () => HttpResponse.json(SLOTS)),
    http.get(`${MODULE}/settings`, () => HttpResponse.json(SETTINGS)),
    http.get(`${MODULE}/appointments`, () => HttpResponse.json(APPOINTMENTS)),
  )
}

function renderTab(canEdit = true) {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })

  return render(
    <QueryClientProvider client={queryClient}>
      <BookingTab workspaceId="w1" assistantId="a1" canEdit={canEdit} />
    </QueryClientProvider>,
  )
}

describe('вкладка «Записи»', () => {
  it('рисует неделю со статусами слотов и клиентом в ячейке', async () => {
    mockApi()
    const { container } = renderTab()

    expect((await screen.findAllByText('Анна')).length).toBeGreaterThan(0)

    const heldCell = container.querySelector(`[data-slot-id="${HELD_SLOT_ID}"]`)
    expect(heldCell).not.toBeNull()
    expect(heldCell).toHaveAttribute('data-status', 'held')
    expect(heldCell?.className).toContain(slotStatusStyles.held.cell)
    expect(within(heldCell as HTMLElement).getByText('+7 999 000-00-00')).toBeInTheDocument()

    const freeCell = container.querySelector(`[data-slot-id="${FREE_SLOT_ID}"]`)
    expect(freeCell).toHaveAttribute('data-status', 'free')
    expect(freeCell?.className).toContain(slotStatusStyles.free.cell)

    const closedCell = container.querySelector(`[data-slot-id="${CLOSED_SLOT_ID}"]`)
    expect(closedCell?.className).toContain(slotStatusStyles.closed.cell)

    for (const label of ['Пн', 'Вт', 'Ср', 'Чт', 'Пт', 'Сб', 'Вс']) {
      expect(screen.getByRole('columnheader', { name: new RegExp(label) })).toBeInTheDocument()
    }

    for (const label of ['Свободен', 'Ждёт оплату', 'Занят', 'Закрыт']) {
      expect(screen.getAllByText(label).length).toBeGreaterThan(0)
    }

    expect(screen.getByText('Ждут оплату')).toBeInTheDocument()
    expect(screen.getByText(new RegExp(`Часовой пояс: ${TZ}`))).toBeInTheDocument()
  })

  it('скрывает действия слота у роли без прав', async () => {
    mockApi()
    const { container } = renderTab(false)

    expect((await screen.findAllByText('Анна')).length).toBeGreaterThan(0)

    expect(screen.queryByRole('button', { name: 'Добавить слот' })).toBeNull()
    expect(screen.queryByRole('button', { name: /Закрыть слот/ })).toBeNull()
    expect(screen.queryByRole('button', { name: /Освободить слот/ })).toBeNull()
    expect(screen.queryByRole('button', { name: /Добавить слот:/ })).toBeNull()
    expect(screen.getByText(/Роль «Редактор»/)).toBeInTheDocument()

    expect(container.querySelector('[data-status="held"]')).not.toBeNull()
  })
})
