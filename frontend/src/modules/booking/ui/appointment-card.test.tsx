import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, waitFor } from '@testing-library/react'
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

const server = setupServer()

beforeAll(() => server.listen())
afterEach(() => server.resetHandlers())
afterAll(() => server.close())

const APPOINTMENT = {
  id: APPOINTMENT_ID,
  status: 'awaiting_payment',
  client_name: 'Анна',
  client_contact: '+7 999 000-00-00',
  client_channel: 'telegram',
  slot: { id: SLOT_ID, starts_at: '2026-03-10T06:00:00Z', ends_at: '2026-03-10T07:00:00Z' },
  amount: 1500,
  payment_deadline: '2026-03-01T09:30:00Z',
  paid_at: null,
  receipt_attempts: 0,
  receipt_check: null,
  comment: 'Хочу короткую стрижку',
  created_at: '2026-03-01T08:00:00.000Z',
  updated_at: '2026-03-01T08:00:00.000Z',
}

const PAID = {
  ...APPOINTMENT,
  status: 'booked',
  paid_at: '2026-03-01T09:10:00.000Z',
  receipt_attempts: 1,
  receipt_check: {
    verdict: 'accepted',
    reason: null,
    amount: 1500,
    recipient: 'Иванова Анна Петровна',
    paid_at: '2026-03-01T09:05:00.000Z',
    checked_at: '2026-03-01T09:10:00.000Z',
  },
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
      kind: 'receipt_received',
      actor: 'client',
      actor_user_id: null,
      payload: {},
      created_at: '2026-03-01T09:05:00.000Z',
    },
    {
      id: '5e3c8a10-3333-4d40-9f55-000000000003',
      kind: 'paid',
      actor: 'system',
      actor_user_id: null,
      payload: {},
      created_at: '2026-03-01T09:10:00.000Z',
    },
  ],
}

const REVIEW = {
  ...APPOINTMENT,
  status: 'awaiting_payment',
  receipt_attempts: 2,
  receipt_review: true,
  receipt_check: {
    verdict: 'rejected',
    reason: 'Чек не проверен автоматически — нужна ручная проверка.',
    amount: null,
    recipient: null,
    paid_at: null,
    checked_at: '2026-03-01T09:00:00.000Z',
  },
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
      id: '5e3c8a10-3333-4d40-9f55-000000000005',
      kind: 'receipt_needs_review',
      actor: 'system',
      actor_user_id: null,
      payload: { reason: 'Не получилось проверить чек' },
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

describe('карточка записи', () => {
  it('показывает клиента, слот, предоплату и историю событий по-русски', async () => {
    server.use(
      http.get(`${MODULE}/appointments/${APPOINTMENT_ID}`, () =>
        HttpResponse.json({
          ...APPOINTMENT,
          receipt_attempts: 2,
          receipt_check: {
            verdict: 'rejected',
            reason: 'Сумма в чеке меньше предоплаты',
            amount: 1000,
            recipient: 'Иванова Анна Петровна',
            paid_at: '2026-03-01T08:40:00.000Z',
            checked_at: '2026-03-01T08:45:00.000Z',
          },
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
              kind: 'receipt_rejected',
              actor: 'system',
              actor_user_id: null,
              payload: { reason: 'Сумма в чеке меньше предоплаты' },
              created_at: '2026-03-01T08:45:00.000Z',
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
    expect(screen.getByText('Предоплата')).toBeInTheDocument()
    expect(screen.getByText(/1\s500/)).toBeInTheDocument()
    expect(screen.getByText('Попыток с чеком')).toBeInTheDocument()
    expect(screen.getByText('Проверка чека: чек не принят')).toBeInTheDocument()
    expect(screen.getAllByText('Сумма в чеке меньше предоплаты').length).toBeGreaterThan(0)
    expect(screen.getByText(/1\s000/)).toBeInTheDocument()
    expect(screen.getByText('Создана')).toBeInTheDocument()
    expect(screen.getByText('Чек не принят')).toBeInTheDocument()
  })

  it('показывает принятый чек и дату оплаты', async () => {
    server.use(http.get(`${MODULE}/appointments/${APPOINTMENT_ID}`, () => HttpResponse.json(PAID)))
    renderCard()

    expect(await screen.findByText('Проверка чека: чек принят')).toBeInTheDocument()
    expect(screen.getByText('Иванова Анна Петровна')).toBeInTheDocument()
    expect(screen.getByText('Оплата получена')).toBeInTheDocument()
    expect(screen.getByText('Записан')).toBeInTheDocument()
    expect(screen.getByText('Получен чек')).toBeInTheDocument()
  })

  it('отменяет запись вызовом POST .../cancel', async () => {
    const requests: { method: string; url: string }[] = []

    server.use(
      http.get(`${MODULE}/appointments/${APPOINTMENT_ID}`, () => HttpResponse.json(APPOINTMENT)),
      http.post(`${MODULE}/appointments/${APPOINTMENT_ID}/cancel`, ({ request }) => {
        requests.push({ method: request.method, url: request.url })
        return HttpResponse.json({ ...APPOINTMENT, status: 'cancelled' })
      }),
    )

    const user = userEvent.setup()
    renderCard()

    await user.click(await screen.findByRole('button', { name: 'Отменить запись' }))

    expect(requests).toHaveLength(1)
    expect(requests[0]?.method).toBe('POST')
    expect(requests[0]?.url).toBe(`${MODULE}/appointments/${APPOINTMENT_ID}/cancel`)
  })

  it('для завершённой записи показывает подпись и не даёт отменить', async () => {
    server.use(
      http.get(`${MODULE}/appointments/${APPOINTMENT_ID}`, () =>
        HttpResponse.json({
          ...PAID,
          status: 'completed',
          events: [
            ...PAID.events,
            {
              id: '5e3c8a10-3333-4d40-9f55-000000000004',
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

    expect((await screen.findAllByText('Услуга оказана')).length).toBeGreaterThan(0)
    expect(screen.queryByRole('button', { name: 'Отменить запись' })).toBeNull()
  })

  it('не показывает отмену у роли без прав', async () => {
    server.use(
      http.get(`${MODULE}/appointments/${APPOINTMENT_ID}`, () => HttpResponse.json(APPOINTMENT)),
    )
    renderCard(false)

    expect(await screen.findByText(/Роль «Редактор»/)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Отменить запись' })).toBeNull()
  })

  it('показывает бейдж «чек на проверке» и принимает чек с обязательной причиной', async () => {
    const requests: { method: string; url: string; body: string }[] = []

    server.use(
      http.get(`${MODULE}/appointments/${APPOINTMENT_ID}`, () => HttpResponse.json(REVIEW)),
      http.post(`${MODULE}/appointments/${APPOINTMENT_ID}/receipt/accept`, async ({ request }) => {
        requests.push({
          method: request.method,
          url: request.url,
          body: await request.text(),
        })
        return HttpResponse.json({ ...PAID, events: REVIEW.events })
      }),
    )

    const user = userEvent.setup()
    renderCard()

    // Бейдж и объяснение видны сразу: запись ждёт разбора, а не подтверждена.
    expect((await screen.findAllByText('Чек на проверке')).length).toBeGreaterThan(1)
    expect(screen.getByText(/запись пока не подтверждена/)).toBeInTheDocument()
    expect(screen.queryByText('Чек принят вручную')).toBeNull()

    await user.click(await screen.findByRole('button', { name: 'Принять чек вручную' }))
    const acceptButton = await screen.findByRole('button', { name: 'Принять чек' })
    // Без причины сервер отклонит действие: кнопка заблокирована.
    expect(acceptButton).toBeDisabled()

    await user.type(screen.getByLabelText('Причина'), 'Сумма и получатель сверены вручную')
    await user.click(acceptButton)

    await waitFor(() => expect(requests).toHaveLength(1))
    expect(requests[0]?.method).toBe('POST')
    expect(requests[0]?.url).toBe(`${MODULE}/appointments/${APPOINTMENT_ID}/receipt/accept`)
    expect(JSON.parse(requests[0]?.body ?? '{}')).toEqual({
      reason: 'Сумма и получатель сверены вручную',
    })
  })

  it('прячет ручное принятие чека у роли без прав', async () => {
    server.use(
      http.get(`${MODULE}/appointments/${APPOINTMENT_ID}`, () => HttpResponse.json(REVIEW)),
    )
    renderCard(false)

    expect((await screen.findAllByText('Чек на проверке')).length).toBeGreaterThan(1)
    expect(screen.queryByRole('button', { name: 'Принять чек вручную' })).toBeNull()
    expect(screen.getByText(/Роль «Редактор»/)).toBeInTheDocument()
  })
})
