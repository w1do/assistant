import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen } from '@testing-library/react'
import { http, HttpResponse } from 'msw'
import { setupServer } from 'msw/node'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { afterAll, afterEach, beforeAll, describe, expect, it } from 'vitest'

import { ModulePage } from './module-page'

const API = 'http://localhost:8000/api/v1'

const server = setupServer()

beforeAll(() => server.listen())
afterEach(() => server.resetHandlers())
afterAll(() => server.close())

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

function moduleDto(installed: Record<string, unknown> | null) {
  return {
    key: 'booking',
    name: 'Записи',
    description: 'Календарь слотов и заявки на запись',
    source: 'gitlab',
    available_version: '1.0.0',
    core_api: 1,
    frontend: 'booking',
    scenario_nodes: ['booking'],
    installed,
  }
}

function renderPage(path: string) {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })

  render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          <Route path="/workspaces/:workspaceId/m/:moduleKey/:pageKey" element={<ModulePage />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

describe('ModulePage: страницы модулей уровня проекта', () => {
  it('показывает заглушку, если модуль не установлен на проект', async () => {
    server.use(
      http.get(`${API}/workspaces/w1/modules`, () => HttpResponse.json([moduleDto(null)])),
    )

    renderPage('/workspaces/w1/m/booking/calendar')

    expect(await screen.findByText('Страница модуля недоступна')).toBeInTheDocument()
    expect(screen.getByText(/Модуль «Записи» не установлен на проект/)).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Каталог модулей' })).toHaveAttribute(
      'href',
      '/workspaces/w1/modules',
    )
  })

  it('показывает заглушку для страницы, которой нет в сборке панели', async () => {
    server.use(
      http.get(`${API}/workspaces/w1/modules`, () =>
        HttpResponse.json([
          moduleDto({
            version: '1.0.0',
            status: 'installed',
            error: null,
            installed_at: '2026-01-01T00:00:00Z',
            updated_at: '2026-01-02T00:00:00Z',
          }),
        ]),
      ),
    )

    renderPage('/workspaces/w1/m/booking/unknown')

    expect(await screen.findByText('Страница модуля недоступна')).toBeInTheDocument()
    expect(screen.getByText(/нет в сборке панели/)).toBeInTheDocument()
  })

  it('рендерит страницу модуля, когда он установлен', async () => {
    server.use(
      http.get(`${API}/workspaces/w1/modules`, () =>
        HttpResponse.json([
          moduleDto({
            version: '1.0.0',
            status: 'installed',
            error: null,
            installed_at: '2026-01-01T00:00:00Z',
            updated_at: '2026-01-02T00:00:00Z',
          }),
        ]),
      ),
      http.get(`${API}/workspaces/w1`, () => HttpResponse.json(WORKSPACE)),
      http.get(`${API}/workspaces/w1/assistants`, () => HttpResponse.json([])),
    )

    renderPage('/workspaces/w1/m/booking/calendar')

    expect(await screen.findByRole('heading', { name: 'Записи' })).toBeInTheDocument()
    expect(await screen.findByText('Календарь пока некому открыть')).toBeInTheDocument()
  })
})
