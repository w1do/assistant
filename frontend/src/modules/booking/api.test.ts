import { http, HttpResponse } from 'msw'
import { setupServer } from 'msw/node'
import { afterAll, afterEach, beforeAll, describe, expect, it } from 'vitest'

import {
  changeAppointmentStatus,
  closeSlot,
  createSlot,
  fetchAppointment,
  fetchAppointments,
  fetchBookingSettings,
  fetchSlots,
  releaseSlot,
  saveBookingSettings,
} from './api'

const API = 'http://localhost:8000/api/v1'
const MODULE = `${API}/workspaces/w1/assistants/a1/modules/booking`

interface RecordedCall {
  method: string
  path: string
  query: Record<string, string>
  body: unknown
}

const calls: RecordedCall[] = []

const server = setupServer()

beforeAll(() => server.listen())
afterEach(() => {
  server.resetHandlers()
  calls.length = 0
})
afterAll(() => server.close())

/** Запоминает метод, путь, query и тело: контракт модуля проверяется по факту. */
async function capture(request: Request): Promise<void> {
  const text = await request.clone().text()
  const url = new URL(request.url)
  calls.push({
    method: request.method,
    path: url.pathname.replace('/api/v1', ''),
    query: Object.fromEntries(url.searchParams),
    body: text.length > 0 ? (JSON.parse(text) as unknown) : null,
  })
}

/** Настройки расписания из `Settings` модуля: все поля, значения по умолчанию. */
const SETTINGS = {
  timezone: 'Europe/Moscow',
  slot_duration_minutes: 60,
  work_days: [0, 1, 2, 3, 4],
  work_start: '09:00',
  work_end: '18:00',
  breaks: [{ start: '13:00', end: '14:00' }],
  horizon_days: 14,
  pending_reminder_minutes: 30,
  client_reminder_enabled: true,
  client_reminder_hours: 24,
  auto_release_enabled: true,
}

const SLOT_ID = '2c1f5a6e-1111-4a2b-9c3d-000000000001'
const PENDING_SLOT_ID = '2c1f5a6e-1111-4a2b-9c3d-000000000002'
const APPOINTMENT_ID = '9b7d0f42-2222-4c3e-8a1b-000000000001'

const SLOT_FREE = {
  id: SLOT_ID,
  starts_at: '2026-03-10T07:00:00Z',
  ends_at: '2026-03-10T08:00:00Z',
  status: 'free',
  source: 'grid',
  appointment: null,
}

const SLOT_PENDING = {
  id: PENDING_SLOT_ID,
  starts_at: '2026-03-10T10:00:00Z',
  ends_at: '2026-03-10T11:00:00Z',
  status: 'pending',
  source: 'manual',
  appointment: {
    id: APPOINTMENT_ID,
    status: 'pending',
    client_name: 'Анна',
    client_contact: null,
    client_channel: 'telegram',
  },
}

/** Заявка панели (`AppointmentView`): слот, перенос и комментарий клиента. */
const APPOINTMENT = {
  id: APPOINTMENT_ID,
  status: 'pending',
  client_name: 'Анна',
  client_contact: '@anna',
  client_channel: 'telegram',
  slot: {
    id: PENDING_SLOT_ID,
    starts_at: '2026-03-10T10:00:00Z',
    ends_at: '2026-03-10T11:00:00Z',
  },
  pending_slot: null,
  comment: 'Хочу короткую стрижку',
  created_at: '2026-03-01T08:00:00Z',
  updated_at: '2026-03-01T08:00:00Z',
}

/** Заявка с запрошенным переносом и журналом (`AppointmentDetail`). */
const APPOINTMENT_DETAIL = {
  ...APPOINTMENT,
  status: 'reschedule_pending',
  pending_slot: {
    id: SLOT_ID,
    starts_at: '2026-03-11T07:00:00Z',
    ends_at: '2026-03-11T08:00:00Z',
  },
  events: [
    {
      id: '5e3c8a10-3333-4d40-9f55-000000000001',
      kind: 'created',
      actor: 'client',
      actor_user_id: null,
      payload: { channel: 'telegram' },
      created_at: '2026-03-01T08:00:00Z',
    },
    {
      id: '5e3c8a10-3333-4d40-9f55-000000000002',
      kind: 'reschedule_requested',
      actor: 'client',
      actor_user_id: null,
      payload: {},
      created_at: '2026-03-02T09:00:00Z',
    },
  ],
}

const BOOKING_SETTINGS = {
  timezone: 'Europe/Moscow',
  slotDurationMinutes: 60,
  workDays: [0, 1, 2, 3, 4],
  workStart: '09:00',
  workEnd: '18:00',
  breaks: [{ start: '13:00', end: '14:00' }],
  horizonDays: 14,
  pendingReminderMinutes: 30,
  clientReminderEnabled: true,
  clientReminderHours: 24,
  autoReleaseEnabled: true,
}

describe('modules/booking/api: контракт с backend', () => {
  it('читает график через GET /settings', async () => {
    server.use(
      http.get(`${MODULE}/settings`, async ({ request }) => {
        await capture(request)
        return HttpResponse.json(SETTINGS)
      }),
    )

    const settings = await fetchBookingSettings('w1', 'a1')

    expect(calls).toEqual([
      {
        method: 'GET',
        path: '/workspaces/w1/assistants/a1/modules/booking/settings',
        query: {},
        body: null,
      },
    ])
    expect(settings).toEqual(BOOKING_SETTINGS)
  })

  it('сохраняет график через PUT /settings телом Settings', async () => {
    server.use(
      http.put(`${MODULE}/settings`, async ({ request }) => {
        await capture(request)
        return HttpResponse.json(SETTINGS)
      }),
    )

    const settings = await saveBookingSettings('w1', 'a1', {
      ...BOOKING_SETTINGS,
      slotDurationMinutes: 30,
      autoReleaseEnabled: false,
    })

    expect(calls).toEqual([
      {
        method: 'PUT',
        path: '/workspaces/w1/assistants/a1/modules/booking/settings',
        query: {},
        body: { ...SETTINGS, slot_duration_minutes: 30, auto_release_enabled: false },
      },
    ])
    expect(settings.slotDurationMinutes).toBe(60)
    expect(settings.autoReleaseEnabled).toBe(true)
  })

  it('читает слоты периода через GET /slots?date_from&date_to', async () => {
    server.use(
      http.get(`${MODULE}/slots`, async ({ request }) => {
        await capture(request)
        return HttpResponse.json({
          timezone: 'Europe/Moscow',
          items: [SLOT_FREE, SLOT_PENDING],
        })
      }),
    )

    const slots = await fetchSlots('w1', 'a1', {
      dateFrom: '2026-03-09',
      dateTo: '2026-03-15',
    })

    expect(calls).toEqual([
      {
        method: 'GET',
        path: '/workspaces/w1/assistants/a1/modules/booking/slots',
        query: { date_from: '2026-03-09', date_to: '2026-03-15' },
        body: null,
      },
    ])
    expect(slots.timezone).toBe('Europe/Moscow')
    expect(slots.items[0]).toMatchObject({ status: 'free', source: 'grid', appointment: null })
    expect(slots.items[1]).toMatchObject({
      status: 'pending',
      source: 'manual',
      startsAt: '2026-03-10T10:00:00Z',
    })
    expect(slots.items[1]?.appointment).toEqual({
      id: APPOINTMENT_ID,
      status: 'pending',
      clientName: 'Анна',
      clientContact: '',
      clientChannel: 'telegram',
    })
  })

  it('создаёт ручной слот через POST /slots', async () => {
    server.use(
      http.post(`${MODULE}/slots`, async ({ request }) => {
        await capture(request)
        return HttpResponse.json({ ...SLOT_FREE, source: 'manual' })
      }),
    )

    const withEndsAt = await createSlot('w1', 'a1', {
      startsAt: '2026-03-12T07:00:00.000Z',
      endsAt: '2026-03-12T08:00:00.000Z',
    })
    const withoutEndsAt = await createSlot('w1', 'a1', { startsAt: '2026-03-12T07:00:00.000Z' })

    expect(calls).toEqual([
      {
        method: 'POST',
        path: '/workspaces/w1/assistants/a1/modules/booking/slots',
        query: {},
        body: { starts_at: '2026-03-12T07:00:00.000Z', ends_at: '2026-03-12T08:00:00.000Z' },
      },
      {
        method: 'POST',
        path: '/workspaces/w1/assistants/a1/modules/booking/slots',
        query: {},
        body: { starts_at: '2026-03-12T07:00:00.000Z' },
      },
    ])
    expect(withEndsAt.source).toBe('manual')
    expect(withoutEndsAt.id).toBe(SLOT_ID)
  })

  it('закрывает и освобождает слот через POST /slots/{id}/close и /release', async () => {
    server.use(
      http.post(`${MODULE}/slots/${SLOT_ID}/close`, async ({ request }) => {
        await capture(request)
        return HttpResponse.json({ ...SLOT_FREE, status: 'closed' })
      }),
      http.post(`${MODULE}/slots/${SLOT_ID}/release`, async ({ request }) => {
        await capture(request)
        return HttpResponse.json({ ...SLOT_FREE, status: 'free' })
      }),
    )

    const closed = await closeSlot('w1', 'a1', SLOT_ID)
    const released = await releaseSlot('w1', 'a1', SLOT_ID)

    expect(calls).toEqual([
      {
        method: 'POST',
        path: `/workspaces/w1/assistants/a1/modules/booking/slots/${SLOT_ID}/close`,
        query: {},
        body: null,
      },
      {
        method: 'POST',
        path: `/workspaces/w1/assistants/a1/modules/booking/slots/${SLOT_ID}/release`,
        query: {},
        body: null,
      },
    ])
    expect(closed.status).toBe('closed')
    expect(released.status).toBe('free')
  })

  it('читает заявки через GET /appointments с фильтрами status и периода', async () => {
    server.use(
      http.get(`${MODULE}/appointments`, async ({ request }) => {
        await capture(request)
        return HttpResponse.json({ items: [APPOINTMENT] })
      }),
    )

    const appointments = await fetchAppointments('w1', 'a1', {
      status: 'pending',
      dateFrom: '2026-03-09',
      dateTo: '2026-03-15',
    })

    expect(calls).toEqual([
      {
        method: 'GET',
        path: '/workspaces/w1/assistants/a1/modules/booking/appointments',
        query: { status: 'pending', date_from: '2026-03-09', date_to: '2026-03-15' },
        body: null,
      },
    ])
    expect(appointments[0]).toMatchObject({
      id: APPOINTMENT_ID,
      status: 'pending',
      clientName: 'Анна',
      clientContact: '@anna',
      comment: 'Хочу короткую стрижку',
      pendingSlot: null,
    })
  })

  it('не отправляет пустые фильтры заявок', async () => {
    server.use(
      http.get(`${MODULE}/appointments`, async ({ request }) => {
        await capture(request)
        return HttpResponse.json({ items: [] })
      }),
    )

    await fetchAppointments('w1', 'a1')

    expect(calls).toEqual([
      {
        method: 'GET',
        path: '/workspaces/w1/assistants/a1/modules/booking/appointments',
        query: {},
        body: null,
      },
    ])
  })

  it('читает заявку с переносом и журналом через GET /appointments/{id}', async () => {
    server.use(
      http.get(`${MODULE}/appointments/${APPOINTMENT_ID}`, async ({ request }) => {
        await capture(request)
        return HttpResponse.json(APPOINTMENT_DETAIL)
      }),
    )

    const appointment = await fetchAppointment('w1', 'a1', APPOINTMENT_ID)

    expect(calls).toEqual([
      {
        method: 'GET',
        path: `/workspaces/w1/assistants/a1/modules/booking/appointments/${APPOINTMENT_ID}`,
        query: {},
        body: null,
      },
    ])
    expect(appointment.status).toBe('reschedule_pending')
    expect(appointment.pendingSlot).toEqual({
      id: SLOT_ID,
      startsAt: '2026-03-11T07:00:00Z',
      endsAt: '2026-03-11T08:00:00Z',
    })
    expect(appointment.events).toEqual([
      {
        id: '5e3c8a10-3333-4d40-9f55-000000000001',
        kind: 'created',
        actor: 'client',
        actorUserId: null,
        payload: { channel: 'telegram' },
        createdAt: '2026-03-01T08:00:00Z',
      },
      {
        id: '5e3c8a10-3333-4d40-9f55-000000000002',
        kind: 'reschedule_requested',
        actor: 'client',
        actorUserId: null,
        payload: {},
        createdAt: '2026-03-02T09:00:00Z',
      },
    ])
  })

  it('подтверждает заявку через POST /appointments/{id}/confirm пустым телом', async () => {
    server.use(
      http.post(`${MODULE}/appointments/${APPOINTMENT_ID}/confirm`, async ({ request }) => {
        await capture(request)
        return HttpResponse.json({ ...APPOINTMENT, status: 'confirmed' })
      }),
    )

    const appointment = await changeAppointmentStatus(
      'w1',
      'a1',
      APPOINTMENT_ID,
      'confirm',
      'причина игнорируется',
    )

    expect(calls).toEqual([
      {
        method: 'POST',
        path: `/workspaces/w1/assistants/a1/modules/booking/appointments/${APPOINTMENT_ID}/confirm`,
        query: {},
        body: {},
      },
    ])
    expect(appointment.status).toBe('confirmed')
  })

  it('отклоняет заявку через POST /appointments/{id}/decline с причиной', async () => {
    server.use(
      http.post(`${MODULE}/appointments/${APPOINTMENT_ID}/decline`, async ({ request }) => {
        await capture(request)
        return HttpResponse.json({ ...APPOINTMENT, status: 'declined' })
      }),
    )

    const withReason = await changeAppointmentStatus(
      'w1',
      'a1',
      APPOINTMENT_ID,
      'decline',
      '  время занято  ',
    )
    const withoutReason = await changeAppointmentStatus('w1', 'a1', APPOINTMENT_ID, 'decline')

    expect(calls).toEqual([
      {
        method: 'POST',
        path: `/workspaces/w1/assistants/a1/modules/booking/appointments/${APPOINTMENT_ID}/decline`,
        query: {},
        body: { reason: 'время занято' },
      },
      {
        method: 'POST',
        path: `/workspaces/w1/assistants/a1/modules/booking/appointments/${APPOINTMENT_ID}/decline`,
        query: {},
        body: {},
      },
    ])
    expect(withReason.status).toBe('declined')
    expect(withoutReason.status).toBe('declined')
  })

  it('отменяет заявку через POST /appointments/{id}/cancel с причиной', async () => {
    server.use(
      http.post(`${MODULE}/appointments/${APPOINTMENT_ID}/cancel`, async ({ request }) => {
        await capture(request)
        return HttpResponse.json({ ...APPOINTMENT, status: 'cancelled' })
      }),
    )

    const appointment = await changeAppointmentStatus(
      'w1',
      'a1',
      APPOINTMENT_ID,
      'cancel',
      'клиент передумал',
    )

    expect(calls).toEqual([
      {
        method: 'POST',
        path: `/workspaces/w1/assistants/a1/modules/booking/appointments/${APPOINTMENT_ID}/cancel`,
        query: {},
        body: { reason: 'клиент передумал' },
      },
    ])
    expect(appointment.status).toBe('cancelled')
  })
})
