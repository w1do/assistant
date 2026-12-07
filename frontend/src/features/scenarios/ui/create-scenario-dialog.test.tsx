import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { http, HttpResponse } from 'msw'
import { setupServer } from 'msw/node'
import type { ReactNode } from 'react'
import { MemoryRouter, Route, Routes, useParams } from 'react-router-dom'
import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest'

import { TooltipProvider } from '@/shared/ui/tooltip'

import { useScenario } from '../hooks'
import { CreateScenarioDialog } from './create-scenario-dialog'
import { ScenarioCanvas } from './scenario-canvas'

const API = 'http://localhost:8000/api/v1'

const server = setupServer()

beforeAll(() => server.listen())
afterEach(() => server.resetHandlers())
afterAll(() => server.close())

const CREATED_SCENARIO_DTO = {
  id: 's1',
  workspace_id: 'w1',
  name: 'Новый сценарий',
  status: 'draft',
  current_version: 0,
  priority: 0,
  triggers: [] as string[],
  is_read_only: false,
  created_at: '2026-01-01T00:00:00Z',
  updated_at: '2026-01-01T00:00:00Z',
  draft_graph: null,
  active_graph: null,
  validation: [],
}

interface CreateScenarioBody {
  name: string
  triggers: string[]
}

function mockCreate() {
  const bodies: CreateScenarioBody[] = []
  let created = CREATED_SCENARIO_DTO

  server.use(
    http.post(`${API}/workspaces/w1/scenarios`, async ({ request }) => {
      const body = (await request.json()) as CreateScenarioBody
      bodies.push(body)
      created = { ...CREATED_SCENARIO_DTO, name: body.name, triggers: body.triggers }
      return HttpResponse.json(created, { status: 201 })
    }),
    http.get(`${API}/workspaces/w1/scenarios/s1`, () => HttpResponse.json(created)),
  )

  return bodies
}

/** Без анимации центрирования jsdom не прокручивает холст кадрами. */
function mockReducedMotion() {
  vi.spyOn(window, 'matchMedia').mockImplementation(
    (query: string) =>
      ({
        matches: query.includes('prefers-reduced-motion'),
        media: query,
        onchange: null,
        addListener: vi.fn(),
        removeListener: vi.fn(),
        addEventListener: vi.fn(),
        removeEventListener: vi.fn(),
        dispatchEvent: vi.fn(),
      }) as unknown as MediaQueryList,
  )
}

function CanvasRoute() {
  const { workspaceId, scenarioId } = useParams()
  const scenarioQuery = useScenario(workspaceId, scenarioId)

  if (!scenarioQuery.data) {
    return <p>Загрузка сценария</p>
  }

  return <ScenarioCanvas workspaceId={workspaceId ?? ''} scenario={scenarioQuery.data} canManage />
}

function renderDialog() {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const wrapper = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
  )

  return render(
    <MemoryRouter initialEntries={['/workspaces/w1/scenarios']}>
      <TooltipProvider>
        <Routes>
          <Route
            path="/workspaces/w1/scenarios"
            element={<CreateScenarioDialog workspaceId="w1" open onOpenChange={() => {}} />}
          />
          <Route path="/workspaces/:workspaceId/scenarios/:scenarioId" element={<CanvasRoute />} />
        </Routes>
      </TooltipProvider>
    </MemoryRouter>,
    { wrapper },
  )
}

describe('CreateScenarioDialog: триггерные фразы', () => {
  beforeEach(() => {
    mockReducedMotion()
  })

  it('создаёт сценарий с триггерами и открывает холст с фразами в полосе триггеров', async () => {
    const user = userEvent.setup()
    const bodies = mockCreate()
    renderDialog()

    await user.type(screen.getByLabelText('Название сценария'), 'Новый сценарий')

    const triggersInput = screen.getByLabelText('Новая триггерная фраза')
    await user.type(triggersInput, '  Цена  {Enter}')
    await user.type(triggersInput, 'Сроки{Enter}')

    expect(screen.getByText('цена')).toBeInTheDocument()
    expect(screen.getByText('сроки')).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Создать сценарий' }))

    await waitFor(() =>
      expect(bodies).toEqual([{ name: 'Новый сценарий', triggers: ['цена', 'сроки'] }]),
    )

    expect(await screen.findByText('Стартовая нода')).toBeInTheDocument()
    const strip = screen.getByLabelText('Триггерные фразы сценария')
    expect(within(strip).getByText('цена')).toBeInTheDocument()
    expect(within(strip).getByText('сроки')).toBeInTheDocument()
  })

  it('создаёт сценарий без триггеров и отправляет пустой список', async () => {
    const user = userEvent.setup()
    const bodies = mockCreate()
    renderDialog()

    await user.type(screen.getByLabelText('Название сценария'), 'Только имя')
    await user.click(screen.getByRole('button', { name: 'Создать сценарий' }))

    await waitFor(() => expect(bodies).toEqual([{ name: 'Только имя', triggers: [] }]))
  })

  it('нормализует пробелы, регистр и дубли фраз', async () => {
    const user = userEvent.setup()
    const bodies = mockCreate()
    renderDialog()

    await user.type(screen.getByLabelText('Название сценария'), 'Новый сценарий')

    const triggersInput = screen.getByLabelText('Новая триггерная фраза')
    await user.type(triggersInput, '  Цена  , ЦЕНА ,цена, Сроки  {Enter}')

    await waitFor(() => expect(screen.getByText('сроки')).toBeInTheDocument())
    expect(screen.getAllByText('цена')).toHaveLength(1)
    expect(screen.queryByText('ЦЕНА')).not.toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Создать сценарий' }))

    await waitFor(() =>
      expect(bodies).toEqual([{ name: 'Новый сценарий', triggers: ['цена', 'сроки'] }]),
    )
  })
})
