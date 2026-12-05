import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { http, HttpResponse } from 'msw'
import { setupServer } from 'msw/node'
import { afterAll, afterEach, beforeAll, describe, expect, it } from 'vitest'

import { AssistantBroadcastsPanel } from './assistant-broadcasts-panel'

const API = 'http://localhost:8000/api/v1'

let createPayload: Record<string, unknown> | null = null

const broadcast = {
  id: 'b-1',
  assistant_id: 'a-1',
  tag: null,
  text: 'Привет',
  status: 'queued',
  total: 3,
  sent: 0,
  failed: 0,
  blocked: 0,
  created_at: '2026-12-05T10:00:00Z',
  started_at: null,
  finished_at: null,
}

const server = setupServer(
  http.get(`${API}/workspaces/w-1/assistants/a-1/broadcasts`, () => HttpResponse.json([])),
  http.post(`${API}/workspaces/w-1/assistants/a-1/broadcasts`, async ({ request }) => {
    createPayload = (await request.json()) as Record<string, unknown>
    return HttpResponse.json({ ...broadcast, text: createPayload.text }, { status: 201 })
  }),
  http.get(`${API}/workspaces/w-1/assistants/a-1/users/tags`, () =>
    HttpResponse.json([{ tag: 'vip', count: 3 }]),
  ),
  http.get(`${API}/workspaces/w-1/assistants/a-1/users`, () =>
    HttpResponse.json({ items: [], total: 3 }),
  ),
)

beforeAll(() => server.listen({ onUnhandledFrame: 'error' }))
afterEach(() => {
  server.resetHandlers()
  createPayload = null
})
afterAll(() => server.close())

function renderPanel() {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  })

  render(
    <QueryClientProvider client={queryClient}>
      <AssistantBroadcastsPanel workspaceId="w-1" assistantId="a-1" canManage />
    </QueryClientProvider>,
  )
}

describe('AssistantBroadcastsPanel form', () => {
  it('валидирует пустой текст и не отправляет рассылку', async () => {
    const user = userEvent.setup()
    renderPanel()

    await screen.findByText('История рассылок')
    await user.click(screen.getByRole('button', { name: 'Отправить рассылку' }))

    expect(await screen.findByText('Введите текст рассылки')).toBeInTheDocument()
    expect(createPayload).toBeNull()
  })

  it('подтверждает и отправляет рассылку по всем пользователям', async () => {
    const user = userEvent.setup()
    renderPanel()

    const recipients = await screen.findAllByText(/Все пользователи \(3\)/)
    expect(recipients.length).toBeGreaterThan(0)
    await user.type(screen.getByLabelText('Текст рассылки'), 'Новая коллекция')
    await user.click(screen.getByRole('button', { name: 'Отправить рассылку' }))

    const dialog = await screen.findByRole('dialog')
    expect(dialog).toHaveTextContent('Запустить рассылку?')
    await user.click(screen.getByRole('button', { name: 'Запустить' }))

    await waitFor(() => {
      expect(createPayload).toEqual({ tag: null, text: 'Новая коллекция' })
    })
  })
})
