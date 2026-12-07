import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen } from '@testing-library/react'
import { http, HttpResponse } from 'msw'
import { setupServer } from 'msw/node'
import { MemoryRouter } from 'react-router-dom'
import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest'

import { AdminPage } from './admin'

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

const server = setupServer(
  http.get(`${API}/admin/billing/settings`, () =>
    HttpResponse.json({ request_price_minor: 250, updated_at: null }),
  ),
  http.get(`${API}/admin/accounts`, () => HttpResponse.json([])),
  http.get(`${API}/admin/promo-codes`, () => HttpResponse.json([])),
)

beforeAll(() => server.listen({ onUnhandledFrame: 'error' }))
afterEach(() => server.resetHandlers())
afterAll(() => server.close())

beforeEach(() => {
  auth.user = { isSuperadmin: false, fullName: 'Иван Петров', email: 'ivan@example.ru' }
})

function renderAdminPage() {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  })

  render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter>
        <AdminPage />
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

describe('AdminPage: доступ суперадминистратора', () => {
  it('скрывает админку от обычного пользователя', () => {
    renderAdminPage()

    expect(screen.getByText('Доступ только суперадминистратору')).toBeInTheDocument()
    expect(screen.queryByRole('tab', { name: 'Цена запроса' })).not.toBeInTheDocument()
    expect(screen.queryByRole('heading', { name: 'Админ-панель' })).not.toBeInTheDocument()
  })

  it('открывает разделы суперадминистратору', async () => {
    auth.user = { isSuperadmin: true, fullName: 'Иван Петров', email: 'ivan@example.ru' }
    renderAdminPage()

    expect(screen.getByRole('heading', { name: 'Админ-панель' })).toBeInTheDocument()
    expect(screen.getByRole('tab', { name: 'Цена запроса' })).toBeInTheDocument()
    expect(screen.getByRole('tab', { name: 'Аккаунты' })).toBeInTheDocument()
    expect(screen.getByRole('tab', { name: 'Промокоды' })).toBeInTheDocument()
    expect(await screen.findByLabelText('Стоимость одного запроса, ₽')).toBeInTheDocument()
  })
})
