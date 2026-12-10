import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen } from '@testing-library/react'
import { http, HttpResponse } from 'msw'
import { setupServer } from 'msw/node'
import { afterAll, afterEach, beforeAll, describe, expect, it } from 'vitest'

import { RequestLogsPanel } from './request-logs-panel'

const API = 'http://localhost:8000/api/v1'

const REQUEST_LOG_DTO = {
  id: 'log-1',
  channel: 'avito',
  external_user_id: 'avito-user-42',
  question: 'Сколько идёт доставка в Казань?',
  answer: 'Два дня.',
  status: 'succeeded',
  error_code: null,
  error_message: null,
  duration_ms: 420,
  base_price_minor: 250,
  price_minor: 250,
  charged_minor: 250,
  scenario_id: null,
  node_id: null,
  is_fallback: false,
  created_at: '2026-03-01T10:00:00Z',
}

const FAILED_REQUEST_LOG_DTO = {
  ...REQUEST_LOG_DTO,
  id: 'log-2',
  answer: null,
  status: 'failed',
  error_code: 'llm_provider_error',
  error_message: 'Провайдер LLM вернул ошибку',
  charged_minor: 0,
}

const server = setupServer(
  http.get(`${API}/workspaces/w-1/assistants/a-1/request-logs`, () =>
    HttpResponse.json([REQUEST_LOG_DTO]),
  ),
)

beforeAll(() => server.listen({ onUnhandledFrame: 'error' }))
afterEach(() => server.resetHandlers())
afterAll(() => server.close())

describe('RequestLogsPanel', () => {
  it('показывает запрос, канал, статус и списанную сумму в рублях', async () => {
    const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })

    render(
      <QueryClientProvider client={queryClient}>
        <RequestLogsPanel workspaceId="w-1" assistantId="a-1" />
      </QueryClientProvider>,
    )

    expect(await screen.findByText('Сколько идёт доставка в Казань?')).toBeInTheDocument()
    expect(screen.getByText('Avito')).toBeInTheDocument()
    expect(screen.getByText('Успешно')).toBeInTheDocument()
    expect(screen.getByText(/2,50\s*₽/)).toBeInTheDocument()
  })

  it('показывает текст ошибки у запроса со статусом failed', async () => {
    server.use(
      http.get(`${API}/workspaces/w-1/assistants/a-1/request-logs`, () =>
        HttpResponse.json([FAILED_REQUEST_LOG_DTO]),
      ),
    )
    const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })

    render(
      <QueryClientProvider client={queryClient}>
        <RequestLogsPanel workspaceId="w-1" assistantId="a-1" />
      </QueryClientProvider>,
    )

    expect(await screen.findByText('Ошибка')).toBeInTheDocument()
    expect(screen.getByText('Провайдер LLM вернул ошибку')).toHaveAttribute(
      'title',
      'Провайдер LLM вернул ошибку',
    )
  })
})
