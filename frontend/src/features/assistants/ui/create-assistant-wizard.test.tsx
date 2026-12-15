import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { http, HttpResponse } from 'msw'
import { setupServer } from 'msw/node'
import { MemoryRouter } from 'react-router-dom'
import { afterAll, afterEach, beforeAll, describe, expect, it, vi } from 'vitest'

import { CreateAssistantWizard } from './create-assistant-wizard'

const API = 'http://localhost:8000/api/v1'

const assistantDto = {
  id: 'a-1',
  workspace_id: 'w-1',
  name: 'Поддержка клиентов',
  avatar_url: null,
  bot_token_masked: '1234...12345',
  bot_username: 'support_bot',
  admin_ids: [],
  system_prompt: '',
  tone: 'friendly',
  language: 'ru',
  is_active: false,
  webhook_status: 'none',
  webhook_error: null,
  reactivation_enabled: false,
  reactivation_days: null,
  reactivation_text: null,
  documents_count: 0,
  created_at: '2026-01-01T00:00:00Z',
  updated_at: '2026-01-01T00:00:00Z',
}

let createPayload: Record<string, unknown> | null = null

const server = setupServer(
  http.post(`${API}/workspaces/w-1/assistants`, async ({ request }) => {
    createPayload = (await request.json()) as Record<string, unknown>
    return HttpResponse.json(assistantDto, { status: 201 })
  }),
  http.get(`${API}/workspaces/w-1/assistants/a-1/documents`, () => HttpResponse.json([])),
  http.get(`${API}/workspaces/w-1/assistants/a-1/external-knowledge`, () =>
    HttpResponse.json({
      enabled: false,
      url: null,
      project_id: null,
      api_key_masked: null,
    }),
  ),
)

beforeAll(() => server.listen({ onUnhandledFrame: 'error' }))
afterEach(() => {
  server.resetHandlers()
  createPayload = null
})
afterAll(() => server.close())

function renderWizard() {
  const queryClient = new QueryClient({
    defaultOptions: {
      queries: { retry: false },
      mutations: { retry: false },
    },
  })
  const onOpenChange = vi.fn()

  render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter>
        <CreateAssistantWizard workspaceId="w-1" open onOpenChange={onOpenChange} />
      </MemoryRouter>
    </QueryClientProvider>,
  )

  return { onOpenChange }
}

describe('CreateAssistantWizard', () => {
  it('проводит по шагам и создаёт ассистента с введёнными данными', async () => {
    const user = userEvent.setup()
    const { onOpenChange } = renderWizard()

    expect(screen.getByRole('heading', { name: /Новый ассистент · Основное/ })).toBeInTheDocument()

    await user.type(screen.getByLabelText('Название ассистента'), 'Поддержка клиентов')
    await user.click(screen.getByRole('button', { name: /Далее/ }))

    expect(
      await screen.findByRole('heading', { name: /Новый ассистент · Подключение/ }),
    ).toBeInTheDocument()

    await user.type(
      screen.getByLabelText('Токен бота'),
      '123456789:AAH-abcdefghijklmnopqrstuvwxyz12345',
    )
    await user.click(screen.getByRole('button', { name: /Далее/ }))

    expect(
      await screen.findByRole('heading', { name: /Новый ассистент · Личность/ }),
    ).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Поддержка клиентов' }))
    await user.click(screen.getByRole('button', { name: /Создать ассистента/ }))

    expect(
      await screen.findByRole('heading', { name: /Новый ассистент · База знаний/ }),
    ).toBeInTheDocument()

    expect(createPayload).toMatchObject({
      name: 'Поддержка клиентов',
      bot_token: '123456789:AAH-abcdefghijklmnopqrstuvwxyz12345',
      tone: 'friendly',
      language: 'ru',
    })

    await user.click(screen.getByRole('button', { name: 'Пропустить' }))
    expect(
      await screen.findByRole('heading', { name: /Новый ассистент · Тест/ }),
    ).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: /Завершить/ }))

    await waitFor(() => {
      expect(onOpenChange).toHaveBeenCalledWith(false)
    })
  })

  it('не пропускает шаг с пустым названием', async () => {
    const user = userEvent.setup()
    renderWizard()

    await user.click(screen.getByRole('button', { name: /Далее/ }))

    expect(
      await screen.findByText('Название должно содержать минимум 2 символа'),
    ).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: /Новый ассистент · Основное/ })).toBeInTheDocument()
  })
})
