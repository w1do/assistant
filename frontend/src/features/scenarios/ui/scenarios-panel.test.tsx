import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { http, HttpResponse } from 'msw'
import { setupServer } from 'msw/node'
import type { ReactNode } from 'react'
import { MemoryRouter } from 'react-router-dom'
import { afterAll, afterEach, beforeAll, describe, expect, it } from 'vitest'

import { TooltipProvider } from '@/shared/ui/tooltip'

import { ScenariosPanel } from './scenarios-panel'

const API = 'http://localhost:8000/api/v1'

const server = setupServer()

beforeAll(() => server.listen())
afterEach(() => server.resetHandlers())
afterAll(() => server.close())

const SCENARIO_DTO = {
  id: 's1',
  workspace_id: 'w1',
  name: 'Приветствие',
  status: 'draft',
  current_version: 0,
  priority: 0,
  triggers: ['привет', 'цена'],
  is_read_only: false,
  created_at: '2026-01-01T00:00:00Z',
  updated_at: '2026-01-01T00:00:00Z',
}

function mockTemplates() {
  server.use(http.get(`${API}/workspaces/w1/scenarios/templates`, () => HttpResponse.json([])))
}

function renderPanel(canManage = true) {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const wrapper = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
  )

  return render(
    <MemoryRouter>
      <TooltipProvider>
        <ScenariosPanel workspaceId="w1" canManage={canManage} />
      </TooltipProvider>
    </MemoryRouter>,
    { wrapper },
  )
}

describe('ScenariosPanel: триггеры и удаление', () => {
  it('показывает фразы сценария и удаляет его после подтверждения', async () => {
    const user = userEvent.setup()
    let deleted = false
    server.use(
      http.get(`${API}/workspaces/w1/scenarios`, () =>
        HttpResponse.json(deleted ? [] : [SCENARIO_DTO]),
      ),
      http.delete(`${API}/workspaces/w1/scenarios/s1`, () => {
        deleted = true
        return new HttpResponse(null, { status: 204 })
      }),
    )
    mockTemplates()

    renderPanel()

    expect(await screen.findByText('Приветствие')).toBeInTheDocument()
    expect(screen.getByText('привет')).toBeInTheDocument()
    expect(screen.getByText('2 / 30')).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Удалить сценарий Приветствие' }))

    const dialog = await screen.findByRole('dialog')
    expect(within(dialog).getByText('Удалить сценарий?')).toBeInTheDocument()

    await user.click(within(dialog).getByRole('button', { name: 'Удалить сценарий' }))

    await waitFor(() => expect(screen.queryByText('Приветствие')).not.toBeInTheDocument())
    expect(deleted).toBe(true)
  })

  it('прячет удаление и правку фраз у сценария «только чтение»', async () => {
    server.use(
      http.get(`${API}/workspaces/w1/scenarios`, () =>
        HttpResponse.json([{ ...SCENARIO_DTO, is_read_only: true }]),
      ),
    )
    mockTemplates()

    renderPanel()

    expect(await screen.findByText('Приветствие')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /Удалить сценарий/ })).not.toBeInTheDocument()
    expect(screen.queryByLabelText('Новая триггерная фраза')).not.toBeInTheDocument()
    expect(screen.getByText('2 / 30')).toBeInTheDocument()
  })

  it('прячет удаление у роли «Редактор», оставляя фразы для просмотра', async () => {
    server.use(http.get(`${API}/workspaces/w1/scenarios`, () => HttpResponse.json([SCENARIO_DTO])))

    renderPanel(false)

    expect(await screen.findByText('Приветствие')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /Удалить сценарий/ })).not.toBeInTheDocument()
    expect(screen.queryByLabelText('Новая триггерная фраза')).not.toBeInTheDocument()
    expect(screen.getByText('привет')).toBeInTheDocument()
  })
})
