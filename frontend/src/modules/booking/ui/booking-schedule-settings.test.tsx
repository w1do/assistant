import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { http, HttpResponse } from 'msw'
import { setupServer } from 'msw/node'
import { afterAll, afterEach, beforeAll, describe, expect, it, vi } from 'vitest'

import { BookingScheduleSettings } from './booking-schedule-settings'

const API = 'http://localhost:8000/api/v1'
const MODULE = `${API}/workspaces/w1/assistants/a1/modules/booking`

const server = setupServer()

beforeAll(() => server.listen())
afterEach(() => server.resetHandlers())
afterAll(() => server.close())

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
  client_reminder_hours: 2,
  auto_release_enabled: true,
}

function renderSettings(canEdit = true) {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })

  return render(
    <QueryClientProvider client={queryClient}>
      <BookingScheduleSettings
        workspaceId="w1"
        assistantId="a1"
        settings={{}}
        canEdit={canEdit}
        onSave={vi.fn()}
      />
    </QueryClientProvider>,
  )
}

describe('настройки графика записи', () => {
  it('не отправляет график, если конец дня раньше начала', async () => {
    const saved: unknown[] = []

    server.use(
      http.get(`${MODULE}/settings`, () => HttpResponse.json(SETTINGS)),
      http.put(`${MODULE}/settings`, async ({ request }) => {
        saved.push(await request.json())
        return HttpResponse.json(SETTINGS)
      }),
    )

    const user = userEvent.setup()
    renderSettings()

    const workEnd = await screen.findByLabelText('Конец дня')
    fireEvent.change(workEnd, { target: { value: '08:00' } })

    await user.click(screen.getByRole('button', { name: 'Сохранить график' }))

    expect(await screen.findByText('Конец дня должен быть позже начала')).toBeInTheDocument()
    expect(saved).toHaveLength(0)
  })

  it('сохраняет график PUT-запросом в snake_case', async () => {
    const saved: unknown[] = []

    server.use(
      http.get(`${MODULE}/settings`, () => HttpResponse.json(SETTINGS)),
      http.put(`${MODULE}/settings`, async ({ request }) => {
        saved.push(await request.json())
        return HttpResponse.json(SETTINGS)
      }),
    )

    const user = userEvent.setup()
    renderSettings()

    const duration = await screen.findByLabelText('Длительность слота, мин')
    fireEvent.change(duration, { target: { value: '30' } })

    await user.click(screen.getByRole('button', { name: 'Сохранить график' }))

    await waitFor(() => expect(saved).toHaveLength(1))
    expect(saved[0]).toMatchObject({
      timezone: 'Europe/Moscow',
      slot_duration_minutes: 30,
      work_days: [0, 1, 2, 3, 4],
      work_start: '09:00',
      work_end: '18:00',
      breaks: [{ start: '13:00', end: '14:00' }],
      horizon_days: 14,
      pending_reminder_minutes: 30,
      client_reminder_enabled: true,
      client_reminder_hours: 2,
      auto_release_enabled: true,
    })
  })

  it('запрещает сохранять график роли без прав', async () => {
    server.use(http.get(`${MODULE}/settings`, () => HttpResponse.json(SETTINGS)))
    renderSettings(false)

    expect(await screen.findByLabelText('Конец дня')).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Сохранить график' })).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Добавить перерыв' })).toBeDisabled()
    expect(screen.getByText(/Роль «Редактор»/)).toBeInTheDocument()
  })
})
