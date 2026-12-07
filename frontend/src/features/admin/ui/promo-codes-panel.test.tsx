import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { http, HttpResponse } from 'msw'
import { setupServer } from 'msw/node'
import { afterAll, afterEach, beforeAll, describe, expect, it } from 'vitest'

import { Toaster } from '@/shared/ui/sonner'

import { PromoCodesPanel } from './promo-codes-panel'

const API = 'http://localhost:8000/api/v1'

const PROMO_DTO = {
  id: 'p-1',
  code: 'USED',
  kind: 'bonus',
  percent: 50,
  discount_days: null,
  expires_at: null,
  max_redemptions: null,
  redemptions_count: 2,
  is_active: true,
  created_at: '2026-12-01T10:00:00Z',
}

const server = setupServer()

beforeAll(() => server.listen({ onUnhandledFrame: 'error' }))
afterEach(() => server.resetHandlers())
afterAll(() => server.close())

function renderPanel() {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  })

  render(
    <QueryClientProvider client={queryClient}>
      <PromoCodesPanel />
      <Toaster />
    </QueryClientProvider>,
  )
}

describe('PromoCodesPanel: удаление промокода', () => {
  it('показывает текст ошибки 409 из ответа сервера', async () => {
    const user = userEvent.setup()
    server.use(
      http.get(`${API}/admin/promo-codes`, () => HttpResponse.json([PROMO_DTO])),
      http.delete(`${API}/admin/promo-codes/p-1`, () =>
        HttpResponse.json(
          {
            error: {
              code: 'promo_code_in_use',
              message: 'Промокод уже использован: удалить нельзя, деактивируйте его (is_active=false)',
            },
          },
          { status: 409 },
        ),
      ),
    )

    renderPanel()

    expect(await screen.findByText('USED')).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Удалить промокод USED' }))
    const dialog = await screen.findByRole('dialog')
    await user.click(within(dialog).getByRole('button', { name: 'Удалить' }))

    expect(await screen.findByText(/деактивируйте его/)).toBeInTheDocument()
    expect(screen.getByText('USED')).toBeInTheDocument()
  })
})
