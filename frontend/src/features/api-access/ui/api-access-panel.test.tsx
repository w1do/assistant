import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { http, HttpResponse } from 'msw'
import { setupServer } from 'msw/node'
import { afterAll, afterEach, beforeAll, describe, expect, it } from 'vitest'

import { ApiAccessPanel } from './api-access-panel'

const API = 'http://localhost:8000/api/v1'
const FULL_KEY = 'ak_live_1234567890abcdef'

interface ApiKeyDto {
  id: string
  masked: string
  prefix: string
  last4: string
  is_active: boolean
  created_at: string
  revoked_at: string | null
  last_used_at: string | null
  key?: string
}

let keys: ApiKeyDto[] = []

const server = setupServer(
  http.get(`${API}/workspaces/w-1/assistants/a-1/api-keys`, () => HttpResponse.json(keys)),
  http.post(`${API}/workspaces/w-1/assistants/a-1/api-keys`, () => {
    const created: ApiKeyDto = {
      id: 'k-1',
      masked: 'ak_live_…cdef',
      prefix: 'ak_live',
      last4: 'cdef',
      is_active: true,
      created_at: '2026-03-01T10:00:00Z',
      revoked_at: null,
      last_used_at: null,
      key: FULL_KEY,
    }
    keys = [created]
    return HttpResponse.json(created, { status: 201 })
  }),
)

beforeAll(() => server.listen({ onUnhandledFrame: 'error' }))
afterEach(() => {
  server.resetHandlers()
  keys = []
})
afterAll(() => server.close())

function renderPanel() {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  })

  render(
    <QueryClientProvider client={queryClient}>
      <ApiAccessPanel workspaceId="w-1" assistantId="a-1" canManage />
    </QueryClientProvider>,
  )
}

describe('ApiAccessPanel: показ ключа один раз', () => {
  it('показывает полный ключ в диалоге и забывает его после закрытия', async () => {
    const user = userEvent.setup()
    renderPanel()

    expect(await screen.findByText('Ключ ещё не выпущен')).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Создать ключ' }))

    expect(await screen.findByText(FULL_KEY)).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Скопировать ключ' }))
    expect(await navigator.clipboard.readText()).toBe(FULL_KEY)

    await user.click(screen.getByRole('button', { name: 'Понятно' }))

    await waitFor(() => {
      expect(screen.queryByText(FULL_KEY)).not.toBeInTheDocument()
    })
    expect((await screen.findAllByText('ak_live_…cdef')).length).toBeGreaterThan(0)
    expect(screen.getByRole('button', { name: 'Перевыпустить' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Создать ключ' })).not.toBeInTheDocument()
  })
})
