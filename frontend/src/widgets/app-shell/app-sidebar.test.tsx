import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { http, HttpResponse } from 'msw'
import { setupServer } from 'msw/node'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest'

import { TooltipProvider } from '@/shared/ui/tooltip'

import { AppSidebar } from './app-sidebar'

const API = 'http://localhost:8000/api/v1'
const NAV_SECTIONS_KEY = 'assistant-platform:nav-sections'

const auth = vi.hoisted(() => ({
  user: { isSuperadmin: false, fullName: 'Иван Петров', email: 'ivan@example.ru' } as {
    isSuperadmin: boolean
    fullName: string
    email: string
  } | null,
}))

vi.mock('@/features/auth/auth-context', () => ({
  useAuth: () => ({ user: auth.user }),
}))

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

const INSTALLATION = {
  version: '1.0.0',
  status: 'installed',
  error: null,
  installed_at: '2026-01-01T00:00:00Z',
  updated_at: '2026-01-02T00:00:00Z',
}

/** Каталог проекта: «Записи» есть в реестре панели, «CRM» — нет. */
const MODULES = [
  {
    key: 'booking',
    name: 'Записи',
    description: 'Календарь слотов и заявки на запись',
    source: 'gitlab',
    available_version: '1.0.0',
    core_api: 1,
    frontend: 'booking',
    scenario_nodes: ['booking'],
    installed: INSTALLATION,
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
    installed: INSTALLATION,
  },
]

const server = setupServer(
  http.get(`${API}/workspaces`, () => HttpResponse.json([WORKSPACE])),
  http.get(`${API}/workspaces/w1/modules`, () => HttpResponse.json(MODULES)),
)

beforeAll(() => server.listen({ onUnhandledFrame: 'error' }))
afterEach(() => {
  server.resetHandlers()
  window.localStorage.clear()
})
afterAll(() => server.close())

beforeEach(() => {
  auth.user = { isSuperadmin: false, fullName: 'Иван Петров', email: 'ivan@example.ru' }
})

function renderSidebar(path = '/workspaces/w1') {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })

  return render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter initialEntries={[path]}>
        <TooltipProvider>
          <Routes>
            <Route path="/workspaces/:workspaceId/*" element={<AppSidebar />} />
            <Route path="*" element={<AppSidebar />} />
          </Routes>
        </TooltipProvider>
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

describe('AppSidebar: группы навигации', () => {
  it('делит навигацию на «Основное», «Модули» и «Системные»', async () => {
    renderSidebar()

    expect(screen.getByRole('button', { name: 'Основное' })).toHaveAttribute('aria-expanded', 'true')
    expect(screen.getByRole('button', { name: 'Модули' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Системные' })).toBeInTheDocument()

    expect(screen.getByRole('link', { name: 'Ассистенты' })).toHaveAttribute(
      'href',
      '/workspaces/w1?tab=assistants',
    )
    expect(screen.getByRole('link', { name: 'Каталог модулей' })).toHaveAttribute(
      'href',
      '/workspaces/w1/modules',
    )
  })

  it('показывает только установленные модули с фронтенд-частью в реестре', async () => {
    renderSidebar()

    const modulesGroup = screen.getByRole('button', { name: 'Модули' })
    expect(await screen.findByRole('button', { name: 'Записи' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'CRM' })).not.toBeInTheDocument()
    expect(modulesGroup).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: 'Календарь' })).not.toBeInTheDocument()
  })

  it('раскрывает страницы модуля и запоминает раскрытие', async () => {
    const user = userEvent.setup()
    const { unmount } = renderSidebar()

    await user.click(await screen.findByRole('button', { name: 'Записи' }))

    expect(screen.getByRole('link', { name: 'Календарь' })).toHaveAttribute(
      'href',
      '/workspaces/w1/m/booking/calendar',
    )
    expect(JSON.parse(window.localStorage.getItem(NAV_SECTIONS_KEY) ?? '{}')).toEqual({
      'module:booking': true,
    })

    unmount()
    renderSidebar()

    expect(await screen.findByRole('link', { name: 'Календарь' })).toBeInTheDocument()
  })

  it('раскрывает модуль с открытой страницей и подсвечивает её', async () => {
    renderSidebar('/workspaces/w1/m/booking/calendar')

    const page = await screen.findByRole('link', { name: 'Календарь' })
    expect(page).toHaveAttribute('aria-current', 'page')

    const moduleButton = screen.getByRole('button', { name: 'Записи' })
    expect(moduleButton).toHaveAttribute('aria-expanded', 'true')
  })

  it('предлагает подключить модуль, когда установленных модулей нет', async () => {
    server.use(http.get(`${API}/workspaces/w1/modules`, () => HttpResponse.json([])))
    renderSidebar()

    expect(await screen.findByRole('link', { name: 'Подключить модуль' })).toHaveAttribute(
      'href',
      '/workspaces/w1/modules',
    )
  })

  it('прячет группу «Основное» вместе с пунктами', async () => {
    const user = userEvent.setup()
    renderSidebar()

    await user.click(screen.getByRole('button', { name: 'Основное' }))

    expect(screen.getByRole('button', { name: 'Основное' })).toHaveAttribute(
      'aria-expanded',
      'false',
    )
    expect(screen.queryByRole('link', { name: 'Ассистенты' })).not.toBeInTheDocument()
  })
})

describe('AppSidebar: ссылка на админку', () => {
  it('не показывает админку обычному пользователю', async () => {
    renderSidebar()

    expect(await screen.findByRole('button', { name: 'Системные' })).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: 'Админ-панель' })).not.toBeInTheDocument()
  })

  it('показывает админку суперадминистратору', () => {
    auth.user = { isSuperadmin: true, fullName: 'Иван Петров', email: 'ivan@example.ru' }
    renderSidebar()

    const admin = screen.getByRole('link', { name: 'Админ-панель' })
    expect(admin).toHaveAttribute('href', '/admin')
    expect(within(admin).getByText('Админ-панель')).toBeInTheDocument()
  })
})
