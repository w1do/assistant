import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { http, HttpResponse } from 'msw'
import { setupServer } from 'msw/node'
import { afterAll, afterEach, beforeAll, describe, expect, it } from 'vitest'

import { AppointmentCard } from './appointment-card'

const API = 'http://localhost:8000/api/v1'
const MODULE = `${API}/workspaces/w1/assistants/a1/modules/booking`

/** Идентификаторы в контракте модуля — UUID: `ap1` в пути дал бы 422. */
const APPOINTMENT_ID = '9b7d0f42-2222-4c3e-8a1b-000000000001'
const SLOT_ID = '2c1f5a6e-1111-4a2b-9c3d-000000000002'
const USER_ID = '47f2d0c4-4444-4e51-8b66-000000000001'

const server = setupServer()

beforeAll(() => server.listen())
afterEach(() => server.resetHandlers())
afterAll(() => server.close())

const APPOINTMENT = {
  id: APPOINTMENT_ID,
  status: 'pending',
  client_name: 'Анна',
  client_contact: '+7 999 000-00-00',
  client_channel: 'telegram',
  slot: { id: SLOT_ID, starts_at: '2026-03-10T06:00:00Z', ends_at: '2026-03-10T07:00:00Z' },
  pending_slot: null,
  comment: 'Хочу короткую стрижку',
  created_at: '2026-03-01T08:00:00.000Z',
  updated_at: '2026-03-01T08:00:00.000Z',
}

const CONFIRMED = {
  ...APPOINTMENT,
  status: 'confirmed',
  events: [
    {
      id: '5e3c8a10-3333-4d40-9f55-000000000001',
      kind: 'created',
      actor: 'client',
      actor_user_id: null,
      payload: {},
      created_at: '2026-03-01T08:00:00.000Z',
    },
    {
      id: '5e3c8a10-3333-4d40-9f55-000000000002',
      kind: 'confirmed',
      actor: 'admin',
      actor_user_id: USER_ID,
      payload: {},
      created_at: '2026-03-01T09:00:00.000Z',
    },
  ],
}

function renderCard(canEdit = true) {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })

  return render(
    <QueryClientProvider client={queryClient}>
      <AppointmentCard
        workspaceId="w1"
        assistantId="a1"
        timezone="Europe/Moscow"
        appointmentId={APPOINTMENT_ID}
        canEdit={canEdit}
        onOpenChange={() => undefined}
      />
    </QueryClientProvider>,
  )
}

describe('карточка заявки', () => {
  it('показывает клиента, канал, слот и историю событий по-русски', async () => {
    server.use(
      http.get(`${MODULE}/appointments/${APPOINTMENT_ID}`, () =>
        HttpResponse.json({
          ...CONFIRMED,
          status: 'pending',
          events: [
            {
              id: '5e3c8a10-3333-4d40-9f55-000000000001',
              kind: 'created',
              actor: 'client',
              actor_user_id: null,
              payload: {},
              created_at: '2026-03-01T08:00:00.000Z',
            },
            {
              id: '5e3c8a10-3333-4d40-9f55-000000000002',
              kind: 'reschedule_requested',
              actor: 'client',
              actor_user_id: null,
              payload: { reason: 'Не успеваю' },
              created_at: '2026-03-01T09:00:00.000Z',
            },
          ],
        }),
      ),
    )
    renderCard()

    expect(await screen.findByText('Анна')).toBeInTheDocument()
    expect(screen.getByText(/\+7 999 000-00-00/)).toBeInTheDocument()
    expect(screen.getByText(/Telegram/)).toBeInTheDocument()
    expect(screen.getByText('Хочу короткую стрижку')).toBeInTheDocument()
    expect(screen.getByText('Создана')).toBeInTheDocument()
    expect(screen.getByText('Запрошен перенос')).toBeInTheDocument()
    expect(screen.getByText(/Не успеваю/)).toBeInTheDocument()
    expect(screen.getAllByText(/Клиент ·/).length).toBeGreaterThan(0)
  })

  it('подтверждает заявку вызовом POST .../confirm', async () => {
    const requests: { method: string; url: string }[] = []

    server.use(
      http.get(`${MODULE}/appointments/${APPOINTMENT_ID}`, () =>
        HttpResponse.json({ ...CONFIRMED, status: 'pending' }),
      ),
      http.post(`${MODULE}/appointments/${APPOINTMENT_ID}/confirm`, ({ request }) => {
        requests.push({ method: request.method, url: request.url })
        return HttpResponse.json(CONFIRMED)
      }),
    )

    const user = userEvent.setup()
    renderCard()

    await user.click(await screen.findByRole('button', { name: 'Подтвердить' }))

    expect(requests).toHaveLength(1)
    expect(requests[0]?.method).toBe('POST')
    expect(requests[0]?.url).toBe(`${MODULE}/appointments/${APPOINTMENT_ID}/confirm`)
  })

  it('для завершённой записи показывает подпись и не даёт действий', async () => {
    server.use(
      http.get(`${MODULE}/appointments/${APPOINTMENT_ID}`, () =>
        HttpResponse.json({
          ...CONFIRMED,
          status: 'completed',
          events: [
            ...CONFIRMED.events,
            {
              id: '5e3c8a10-3333-4d40-9f55-000000000003',
              kind: 'completed',
              actor: 'system',
              actor_user_id: null,
              payload: {},
              created_at: '2026-03-10T07:00:00.000Z',
            },
          ],
        }),
      ),
    )
    renderCard()

    expect(await screen.findByText('Завершена')).toBeInTheDocument()
    expect(screen.getByText('Запись завершена')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Подтвердить' })).toBeNull()
    expect(screen.queryByRole('button', { name: 'Отклонить' })).toBeNull()
    expect(screen.queryByRole('button', { name: 'Отменить запись' })).toBeNull()
  })

  it('не показывает решения у роли без прав', async () => {
    server.use(
      http.get(`${MODULE}/appointments/${APPOINTMENT_ID}`, () =>
        HttpResponse.json({ ...CONFIRMED, status: 'pending' }),
      ),
    )
    renderCard(false)

    expect(await screen.findByText(/Роль «Редактор»/)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Подтвердить' })).toBeNull()
    expect(screen.queryByRole('button', { name: 'Отклонить' })).toBeNull()
  })
})
