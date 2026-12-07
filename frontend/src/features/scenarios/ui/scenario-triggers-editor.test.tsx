import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { http, HttpResponse } from 'msw'
import { setupServer } from 'msw/node'
import type { ReactNode } from 'react'
import { afterAll, afterEach, beforeAll, describe, expect, it } from 'vitest'

import type { Scenario } from '@/entities/scenario'

import { ScenarioTriggersEditor } from './scenario-triggers-editor'

const API = 'http://localhost:8000/api/v1'

const server = setupServer()

beforeAll(() => server.listen())
afterEach(() => server.resetHandlers())
afterAll(() => server.close())

const SCENARIO: Scenario = {
  id: 's1',
  workspaceId: 'w1',
  name: 'Приветствие',
  status: 'draft',
  currentVersion: 0,
  priority: 0,
  triggers: ['привет'],
  isReadOnly: false,
  createdAt: '2026-01-01T00:00:00Z',
  updatedAt: '2026-01-01T00:00:00Z',
}

const SCENARIO_DTO = {
  id: 's1',
  workspace_id: 'w1',
  name: 'Приветствие',
  status: 'draft',
  current_version: 0,
  priority: 0,
  triggers: ['привет'],
  is_read_only: false,
  created_at: '2026-01-01T00:00:00Z',
  updated_at: '2026-01-01T00:00:00Z',
  draft_graph: null,
  active_graph: null,
  validation: [],
}

function mockPatch() {
  const bodies: unknown[] = []
  server.use(
    http.patch(`${API}/workspaces/w1/scenarios/s1`, async ({ request }) => {
      const body = (await request.json()) as { triggers: string[] }
      bodies.push(body)
      return HttpResponse.json({ ...SCENARIO_DTO, triggers: body.triggers })
    }),
  )
  return bodies
}

function renderEditor(scenario: Scenario = SCENARIO, canManage = true) {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const wrapper = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
  )

  return render(
    <ScenarioTriggersEditor workspaceId="w1" scenario={scenario} canManage={canManage} />,
    { wrapper },
  )
}

describe('ScenarioTriggersEditor', () => {
  it('показывает фразы и добавляет новую по Enter в нижнем регистре', async () => {
    const user = userEvent.setup()
    const bodies = mockPatch()
    renderEditor()

    expect(screen.getByText('привет')).toBeInTheDocument()
    expect(screen.getByText('1 / 30')).toBeInTheDocument()

    const input = screen.getByLabelText('Новая триггерная фраза')
    await user.type(input, '  Цена  ')
    await user.keyboard('{Enter}')

    await waitFor(() => expect(bodies).toEqual([{ triggers: ['привет', 'цена'] }]))
    expect(input).toHaveValue('')
  })

  it('добавляет фразу по запятой', async () => {
    const user = userEvent.setup()
    const bodies = mockPatch()
    renderEditor()

    const input = screen.getByLabelText('Новая триггерная фраза')
    await user.type(input, 'цена,')
    await waitFor(() => expect(bodies).toEqual([{ triggers: ['привет', 'цена'] }]))
    expect(input).toHaveValue('')
  })

  it('удаляет фразу по крестику на чипе', async () => {
    const user = userEvent.setup()
    const bodies = mockPatch()
    renderEditor()

    await user.click(screen.getByRole('button', { name: 'Удалить фразу «привет»' }))

    await waitFor(() => expect(bodies).toEqual([{ triggers: [] }]))
  })

  it('в режиме только чтения показывает фразы без поля ввода и крестиков', () => {
    renderEditor({ ...SCENARIO, isReadOnly: true })

    expect(screen.getByText('привет')).toBeInTheDocument()
    expect(screen.queryByLabelText('Новая триггерная фраза')).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /Удалить фразу/ })).not.toBeInTheDocument()
    expect(
      screen.getByText(/По этим словам и фразам бот запускает сценарий без обращения к модели/),
    ).toBeInTheDocument()
  })

  it('блокирует ввод, когда достигнут лимит 30 фраз', () => {
    renderEditor({
      ...SCENARIO,
      triggers: Array.from({ length: 30 }, (_, index) => `фраза ${index}`),
    })

    expect(screen.getByText('30 / 30')).toBeInTheDocument()
    expect(screen.getByLabelText('Новая триггерная фраза')).toBeDisabled()
  })
})
