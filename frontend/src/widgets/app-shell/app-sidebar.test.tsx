import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen } from '@testing-library/react'
import { http, HttpResponse } from 'msw'
import { setupServer } from 'msw/node'
import { MemoryRouter } from 'react-router-dom'
import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest'

import { TooltipProvider } from '@/shared/ui/tooltip'

import { AppSidebar } from './app-sidebar'

const API = 'http://localhost:8000/api/v1'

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

const server = setupServer(http.get(`${API}/workspaces`, () => HttpResponse.json([])))

beforeAll(() => server.listen({ onUnhandledFrame: 'error' }))
afterEach(() => server.resetHandlers())
afterAll(() => server.close())

beforeEach(() => {
  auth.user = { isSuperadmin: false, fullName: 'Иван Петров', email: 'ivan@example.ru' }
})

function renderSidebar() {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })

  render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter>
        <TooltipProvider>
          <AppSidebar />
        </TooltipProvider>
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

describe('AppSidebar: ссылка на админку', () => {
  it('не показывает админку обычному пользователю', () => {
    renderSidebar()

    expect(screen.queryByRole('link', { name: 'Админ-панель' })).not.toBeInTheDocument()
  })

  it('показывает админку суперадминистратору', () => {
    auth.user = { isSuperadmin: true, fullName: 'Иван Петров', email: 'ivan@example.ru' }
    renderSidebar()

    expect(screen.getByRole('link', { name: 'Админ-панель' })).toHaveAttribute('href', '/admin')
  })
})
