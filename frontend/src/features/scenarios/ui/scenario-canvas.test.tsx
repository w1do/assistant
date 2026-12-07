import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { http, HttpResponse } from 'msw'
import { setupServer } from 'msw/node'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest'

import type { ScenarioDetail } from '@/entities/scenario'
import { TooltipProvider } from '@/shared/ui/tooltip'

import { ScenarioCanvas } from './scenario-canvas'

const API = 'http://localhost:8000/api/v1'

const server = setupServer()

beforeAll(() => server.listen())
afterEach(() => server.resetHandlers())
afterAll(() => server.close())

const SCENARIO: ScenarioDetail = {
  id: 's1',
  workspaceId: 'w1',
  name: 'Приветствие',
  status: 'draft',
  currentVersion: 0,
  priority: 0,
  triggers: [],
  isReadOnly: false,
  createdAt: '2026-01-01T00:00:00Z',
  updatedAt: '2026-01-01T00:00:00Z',
  draftGraph: null,
  activeGraph: null,
  validation: [
    {
      code: 'empty_text',
      message: 'У ноды «start» пустой текст ответа',
      nodeId: 'start',
      edgeId: null,
    },
    {
      code: 'schema_violation',
      message: 'Сервер: схема сохранённого графа устарела',
      nodeId: null,
      edgeId: null,
    },
  ],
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

function renderCanvas(scenario: ScenarioDetail = SCENARIO) {
  const queryClient = new QueryClient()

  return render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter>
        <TooltipProvider>
          <ScenarioCanvas workspaceId="w1" scenario={scenario} canManage />
        </TooltipProvider>
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

function renderCanvasWithRoutes(scenario: ScenarioDetail = SCENARIO) {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })

  return render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter initialEntries={['/workspaces/w1/scenarios/s1']}>
        <TooltipProvider>
          <Routes>
            <Route
              path="/workspaces/:workspaceId/scenarios/:scenarioId"
              element={<ScenarioCanvas workspaceId="w1" scenario={scenario} canManage />}
            />
            <Route path="/workspaces/:workspaceId" element={<p>Список сценариев проекта</p>} />
          </Routes>
        </TooltipProvider>
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

describe('ScenarioCanvas', () => {
  beforeEach(() => {
    mockReducedMotion()
  })

  it('рисует стартовую ноду и панель проверки с проблемой сервера', () => {
    renderCanvas()

    expect(screen.getByText('Стартовая нода')).toBeInTheDocument()
    expect(screen.getByText('Текст ответа не задан')).toBeInTheDocument()
    expect(screen.getByRole('region', { name: 'Проверка сценария' })).toBeInTheDocument()
    expect(screen.getByText('У ноды «start» пустой текст ответа')).toBeInTheDocument()
    expect(screen.getByText('Сервер: схема сохранённого графа устарела')).toBeInTheDocument()
    expect(screen.getByText(/Публикация заблокирована:/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Опубликовать' })).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Удалить сценарий' })).toBeInTheDocument()
  })

  it('переходит к проблемной ноде по клику в панели проверки', async () => {
    const user = userEvent.setup()
    renderCanvas()

    expect(screen.getByText('Выберите элемент')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: /Перейти к проблеме/ }))

    expect(screen.getByText('Свойства ноды')).toBeInTheDocument()
  })

  it('открывает тест-чат сценария боковой панелью', async () => {
    const user = userEvent.setup()
    renderCanvas()

    await user.click(screen.getByRole('button', { name: /Тест-чат/ }))

    const dialog = await screen.findByRole('dialog')
    expect(within(dialog).getByText('Тест-чат сценария')).toBeInTheDocument()
    expect(
      within(dialog).getByText(/Ветвление «по смыслу» в тест-чате без LLM/),
    ).toBeInTheDocument()
  })

  it('удаляет сценарий после подтверждения и возвращает к списку', async () => {
    const user = userEvent.setup()
    let deleted = false
    server.use(
      http.delete(`${API}/workspaces/w1/scenarios/s1`, () => {
        deleted = true
        return new HttpResponse(null, { status: 204 })
      }),
    )

    renderCanvasWithRoutes()

    await user.click(screen.getByRole('button', { name: 'Удалить сценарий' }))

    const dialog = await screen.findByRole('dialog')
    expect(within(dialog).getByText('Удалить сценарий?')).toBeInTheDocument()
    await user.click(within(dialog).getByRole('button', { name: 'Удалить сценарий' }))

    expect(await screen.findByText('Список сценариев проекта')).toBeInTheDocument()
    expect(deleted).toBe(true)
  })

  it('в режиме только чтения показывает бейдж и блокирует правку, сохранение и публикацию', () => {
    renderCanvas({ ...SCENARIO, isReadOnly: true })

    expect(screen.getByText('Только чтение')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Сохранить' })).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Опубликовать' })).toBeDisabled()
    expect(screen.queryByRole('button', { name: 'Нода' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Удалить сценарий' })).not.toBeInTheDocument()
    expect(screen.getAllByText(/Сценарий доступен только для чтения/).length).toBeGreaterThan(0)
    expect(screen.getByRole('button', { name: /Тест-чат/ })).toBeEnabled()
  })
})
