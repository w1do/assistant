import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen } from '@testing-library/react'
import { http, HttpResponse } from 'msw'
import { setupServer } from 'msw/node'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { afterAll, afterEach, beforeAll, describe, expect, it } from 'vitest'

import { ModulesPage } from './modules'

const API = 'http://localhost:8000/api/v1'

const server = setupServer()

beforeAll(() => server.listen())
afterEach(() => server.resetHandlers())
afterAll(() => server.close())

function workspaceDto(role: string) {
  return {
    id: 'w1',
    name: 'Салон красоты',
    slug: 'salon',
    role,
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
}

const MODULES = [
  {
    key: 'booking',
    name: 'Записи',
    description: 'Календарь слотов и заявки на запись',
    source: 'gitlab',
    available_version: '1.2.0',
    core_api: 1,
    frontend: 'booking',
    scenario_nodes: ['booking_slot'],
    installed: {
      version: '1.1.0',
      status: 'installed',
      error: null,
      installed_at: '2026-01-01T00:00:00Z',
      updated_at: '2026-01-02T00:00:00Z',
    },
  },
  {
    key: 'crm',
    name: 'CRM',
    description: 'Сделки и клиенты',
    source: 'local',
    available_version: '0.1.0',
    core_api: 1,
    frontend: null,
    scenario_nodes: [],
    installed: null,
  },
]

function mockApi(role: string) {
  server.use(
    http.get(`${API}/workspaces/w1`, () => HttpResponse.json(workspaceDto(role))),
    http.get(`${API}/workspaces/w1/modules`, () => HttpResponse.json(MODULES)),
  )
}

function renderPage() {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })

  render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter initialEntries={['/workspaces/w1/modules']}>
        <Routes>
          <Route path="/workspaces/:workspaceId/modules" element={<ModulesPage />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

describe('ModulesPage: каталог модулей проекта', () => {
  it('показывает карточки с версиями и действиями владельца проекта', async () => {
    mockApi('owner')
    renderPage()

    expect(await screen.findByRole('heading', { name: 'Модули' })).toBeInTheDocument()
    expect(await screen.findByText('Записи')).toBeInTheDocument()
    expect(screen.getByText('Календарь слотов и заявки на запись')).toBeInTheDocument()
    expect(screen.getByText('Закрытый GitLab')).toBeInTheDocument()
    expect(screen.getByText('Локальный')).toBeInTheDocument()
    expect(screen.getByText('Установлен')).toBeInTheDocument()
    expect(screen.getByText('Не установлен')).toBeInTheDocument()
    expect(screen.getByText('1.2.0')).toBeInTheDocument()
    expect(screen.getByText('1.1.0')).toBeInTheDocument()

    expect(screen.getByRole('button', { name: 'Обновить до 1.2.0' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Удалить с проекта' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Установить' })).toBeInTheDocument()
  })

  it('скрывает установку и удаление от роли «Редактор»', async () => {
    mockApi('editor')
    renderPage()

    expect(await screen.findByText('Записи')).toBeInTheDocument()
    expect(screen.getByText(/Роль «Редактор»/)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Обновить до 1.2.0' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Удалить с проекта' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Установить' })).not.toBeInTheDocument()
  })
})
