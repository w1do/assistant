import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { http, HttpResponse } from 'msw'
import { setupServer } from 'msw/node'
import { MemoryRouter, Route, Routes, useSearchParams } from 'react-router-dom'
import { afterAll, afterEach, beforeAll, describe, expect, it } from 'vitest'

import { browserTimezone } from '../model/schedule'
import { fromDateTimeInZone, todayDateKey } from '../model/week'
import { BookingWorkspacePage } from './booking-workspace-page'

const API = 'http://localhost:8000/api/v1'
const TZ = 'Europe/Moscow'
const TODAY = todayDateKey(browserTimezone())

const server = setupServer()

beforeAll(() => server.listen())
afterEach(() => {
  server.resetHandlers()
  window.localStorage.clear()
})
afterAll(() => server.close())

function assistantDto(id: string, name: string) {
  return {
    id,
    workspace_id: 'w1',
    name,
    avatar_url: null,
    telegram_bot_id: null,
    bot_token_masked: null,
    bot_username: null,
    admin_ids: [],
    system_prompt: '',
    tone: 'neutral',
    language: 'ru',
    is_active: true,
    webhook_status: 'none',
    webhook_error: null,
    reactivation_enabled: false,
    reactivation_days: null,
    reactivation_text: null,
    api_enabled: false,
    documents_count: 0,
    created_at: '2026-01-01T00:00:00Z',
    updated_at: '2026-01-01T00:00:00Z',
  }
}

function moduleDto(enabled: boolean) {
  return {
    key: 'booking',
    name: 'Записи',
    enabled,
    settings: {},
    frontend: 'booking',
    scenario_nodes: ['booking'],
  }
}

const WORKSPACE = {
  id: 'w1',
  name: 'Салон красоты',
  slug: 'salon',
  role: 'owner',
  created_at: '2026-01-01T00:00:00Z',
  llm_api_key_masked: null,
  llm_defaults: {
    chat_base_url: 'https://api.opencode.ai/v1',
    chat_model: 'gpt-4o-mini',
    embedding_provider: 'openai',
    embedding_base_url: 'https://api.opencode.ai/v1',
    embedding_model: 'text-embedding-3-small',
  },
  embedding_reindex_required: false,
  updated_at: '2026-01-01T00:00:00Z',
}

const SLOTS = {
  timezone: TZ,
  items: [
    {
      id: '2c1f5a6e-1111-4a2b-9c3d-000000000001',
      starts_at: fromDateTimeInZone(TODAY, '10:00', TZ).toISOString(),
      ends_at: fromDateTimeInZone(TODAY, '11:00', TZ).toISOString(),
      status: 'free',
      source: 'grid',
      appointment: null,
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
  prepayment_enabled: false,
  prepayment_amount: 0,
  payment_details: '',
  payment_recipient: '',
  payment_hold_minutes: 30,
  receipt_max_attempts: 3,
  client_reminder_enabled: true,
  client_reminder_hours: 2,
  auto_release_enabled: true,
}

function mockApi({
  assistants,
  enabledModuleIds,
}: {
  assistants: string[]
  enabledModuleIds: string[]
}) {
  const assistantHandlers = assistants.flatMap((assistantId) => [
    http.get(`${API}/workspaces/w1/assistants/${assistantId}/modules`, () =>
      HttpResponse.json([moduleDto(enabledModuleIds.includes(assistantId))]),
    ),
    http.get(`${API}/workspaces/w1/assistants/${assistantId}/modules/booking/slots`, () =>
      HttpResponse.json(SLOTS),
    ),
    http.get(`${API}/workspaces/w1/assistants/${assistantId}/modules/booking/settings`, () =>
      HttpResponse.json(SETTINGS),
    ),
    http.get(`${API}/workspaces/w1/assistants/${assistantId}/modules/booking/appointments`, () =>
      HttpResponse.json({ items: [] }),
    ),
  ])

  server.use(
    http.get(`${API}/workspaces/w1`, () => HttpResponse.json(WORKSPACE)),
    http.get(`${API}/workspaces/w1/assistants`, () =>
      HttpResponse.json(
        assistants.map((assistantId, index) => assistantDto(assistantId, `Бот ${index + 1}`)),
      ),
    ),
    ...assistantHandlers,
  )
}

function LocationProbe() {
  const [searchParams] = useSearchParams()

  return <span data-testid="search">{searchParams.toString()}</span>
}

function renderPage(path = '/workspaces/w1/m/booking/calendar') {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })

  return render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          <Route
            path="/workspaces/:workspaceId/m/:moduleKey/:pageKey"
            element={
              <>
                <LocationProbe />
                <BookingWorkspacePage />
              </>
            }
          />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

describe('страница «Записи» проекта', () => {
  it('открывает календарь ассистента, у которого включён модуль', async () => {
    mockApi({ assistants: ['a1', 'a2'], enabledModuleIds: ['a2'] })
    renderPage()

    expect(await screen.findByRole('heading', { name: 'Записи' })).toBeInTheDocument()

    const assistant = await screen.findByRole('button', { name: 'Бот 2' })
    expect(assistant).toHaveAttribute('aria-pressed', 'true')
    expect(screen.queryByRole('button', { name: 'Бот 1' })).not.toBeInTheDocument()

    expect(await screen.findByText('Ждут оплату')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Настройки графика' })).toHaveAttribute(
      'href',
      '/workspaces/w1/assistants/a2?tab=modules',
    )
    await waitFor(() => {
      expect(screen.getByTestId('search')).toHaveTextContent('assistant=a2')
    })
    expect(window.localStorage.getItem('assistant-platform:booking-assistant:w1')).toBe('a2')
  })

  it('переключает календарь на другого ассистента и запоминает выбор', async () => {
    const user = userEvent.setup()
    mockApi({ assistants: ['a1', 'a2'], enabledModuleIds: ['a1', 'a2'] })
    renderPage()

    await user.click(await screen.findByRole('button', { name: 'Бот 2' }))

    expect(screen.getByRole('button', { name: 'Бот 2' })).toHaveAttribute('aria-pressed', 'true')
    expect(screen.getByRole('button', { name: 'Бот 1' })).toHaveAttribute('aria-pressed', 'false')
    expect(screen.getByTestId('search')).toHaveTextContent('assistant=a2')
    expect(window.localStorage.getItem('assistant-platform:booking-assistant:w1')).toBe('a2')
  })

  it('открывает ассистента из адреса страницы', async () => {
    mockApi({ assistants: ['a1', 'a2'], enabledModuleIds: ['a1', 'a2'] })
    renderPage('/workspaces/w1/m/booking/calendar?assistant=a2')

    expect(await screen.findByRole('button', { name: 'Бот 2' })).toHaveAttribute(
      'aria-pressed',
      'true',
    )
  })

  it('объясняет пустое состояние, когда модуль не включён ни у кого', async () => {
    mockApi({ assistants: ['a1'], enabledModuleIds: [] })
    renderPage()

    expect(await screen.findByText('Календарь пока некому открыть')).toBeInTheDocument()
    expect(screen.getByText(/Включите тумблер на вкладке «Модули»/)).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Открыть ассистентов' })).toHaveAttribute(
      'href',
      '/workspaces/w1?tab=assistants',
    )
    expect(screen.queryByRole('link', { name: 'Настройки графика' })).not.toBeInTheDocument()
  })
})
