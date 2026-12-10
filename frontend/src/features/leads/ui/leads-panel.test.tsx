import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { http, HttpResponse } from 'msw'
import { setupServer } from 'msw/node'
import { afterAll, afterEach, beforeAll, describe, expect, it } from 'vitest'

import { LeadsPanel } from './leads-panel'

const API = 'http://localhost:8000/api/v1'

const LEAD_DTO = {
  id: 'lead-1',
  workspace_id: 'w-1',
  assistant_id: 'a-1',
  bot_user_id: null,
  conversation_id: null,
  channel: 'telegram',
  external_user_id: '555000111',
  source: 'chat',
  client_name: 'Анна Смирнова',
  contact: '@anna',
  service: 'Стрижка',
  preferred_time: 'завтра утром',
  comment: 'Прошу после 10:00',
  details: { master: 'Ольга' },
  status: 'new',
  delivery_status: 'partial',
  delivered_count: 1,
  delivery_errors: [{ chat_id: 111, error: 'бот заблокирован' }],
  decided_by: null,
  created_at: '2026-03-01T10:00:00Z',
  updated_at: '2026-03-01T10:00:00Z',
  delivered_at: '2026-03-01T10:00:05Z',
}

const server = setupServer(
  http.get(`${API}/workspaces/w-1/assistants/a-1/leads`, () => HttpResponse.json([LEAD_DTO])),
)

beforeAll(() => server.listen({ onUnhandledFrame: 'error' }))
afterEach(() => server.resetHandlers())
afterAll(() => server.close())

function renderPanel(canManage = true) {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  })

  render(
    <QueryClientProvider client={queryClient}>
      <LeadsPanel workspaceId="w-1" assistantId="a-1" canManage={canManage} />
    </QueryClientProvider>,
  )
}

describe('LeadsPanel', () => {
  it('показывает клиента, услугу, статус и ошибку доставки', async () => {
    renderPanel()

    expect(await screen.findByText('Анна Смирнова')).toBeInTheDocument()
    expect(screen.getByText('@anna')).toBeInTheDocument()
    expect(screen.getByText('Стрижка')).toBeInTheDocument()
    expect(screen.getByText('завтра утром')).toBeInTheDocument()
    expect(screen.getByText('Диалог')).toBeInTheDocument()
    expect(screen.getByText('Новая')).toBeInTheDocument()
    expect(screen.getByText('Частично')).toBeInTheDocument()
    expect(screen.getByText('Администратор 111: бот заблокирован')).toBeInTheDocument()
  })

  it('поясняет, что администраторы не заданы', async () => {
    server.use(
      http.get(`${API}/workspaces/w-1/assistants/a-1/leads`, () =>
        HttpResponse.json([
          {
            ...LEAD_DTO,
            delivery_status: 'no_admins',
            delivered_count: 0,
            delivered_at: null,
            delivery_errors: [{ chat_id: null, error: 'у ассистента не заданы администраторы' }],
          },
        ]),
      ),
    )

    renderPanel()

    expect(await screen.findByText('Нет администраторов')).toBeInTheDocument()
    expect(screen.getByText('Не заданы администраторы')).toBeInTheDocument()
  })

  it('скрывает кнопки решений от редактора', async () => {
    const user = userEvent.setup()
    renderPanel(false)

    await user.click(await screen.findByText('Анна Смирнова'))

    const dialog = await screen.findByRole('dialog')
    expect(within(dialog).getByText('Прошу после 10:00')).toBeInTheDocument()
    expect(within(dialog).getByText('Ольга')).toBeInTheDocument()
    expect(within(dialog).queryByRole('button', { name: 'Отправить повторно' })).toBeNull()
    expect(within(dialog).queryByRole('button', { name: 'Отметить обработанной' })).toBeNull()
  })

  it('отмечает заявку обработанной через PATCH со статусом done', async () => {
    const user = userEvent.setup()
    const patches: unknown[] = []
    server.use(
      http.patch(`${API}/workspaces/w-1/assistants/a-1/leads/lead-1`, async ({ request }) => {
        patches.push(await request.json())
        return HttpResponse.json({ ...LEAD_DTO, status: 'done', decided_by: 7 })
      }),
    )

    renderPanel()

    await user.click(await screen.findByText('Анна Смирнова'))

    const dialog = await screen.findByRole('dialog')
    await user.click(within(dialog).getByRole('button', { name: 'Отметить обработанной' }))

    await waitFor(() => expect(patches).toEqual([{ status: 'done' }]))
    expect(await within(dialog).findByText('Обработана')).toBeInTheDocument()
    expect(within(dialog).getByRole('button', { name: 'Вернуть в новые' })).toBeInTheDocument()
  })

  it('отправляет заявку повторно администраторам', async () => {
    const user = userEvent.setup()
    let resent = 0
    server.use(
      http.post(`${API}/workspaces/w-1/assistants/a-1/leads/lead-1/resend`, () => {
        resent += 1
        return HttpResponse.json(LEAD_DTO)
      }),
    )

    renderPanel()

    await user.click(await screen.findByText('Анна Смирнова'))

    const dialog = await screen.findByRole('dialog')
    await user.click(within(dialog).getByRole('button', { name: 'Отправить повторно' }))

    await waitFor(() => expect(resent).toBe(1))
  })
})
