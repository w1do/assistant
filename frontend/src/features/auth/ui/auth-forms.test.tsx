import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { http, HttpResponse } from 'msw'
import { setupServer } from 'msw/node'
import type { ReactNode } from 'react'
import { MemoryRouter } from 'react-router-dom'
import { afterAll, afterEach, beforeAll, describe, expect, it } from 'vitest'

import { Toaster } from '@/shared/ui/sonner'

import { AuthProvider } from '../auth-provider'
import { LoginForm } from './login-form'
import { RegisterForm } from './register-form'

const API = 'http://localhost:8000/api/v1'

const server = setupServer(
  http.post(`${API}/auth/refresh`, () =>
    HttpResponse.json(
      { error: { code: 'invalid_refresh_token', message: 'Сессия истекла', details: null } },
      { status: 401 },
    ),
  ),
)

beforeAll(() => server.listen({ onUnhandledFrame: 'error' }))
afterEach(() => server.resetHandlers())
afterAll(() => server.close())

function renderWithProviders(ui: ReactNode) {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  })

  return render(
    <QueryClientProvider client={queryClient}>
      <AuthProvider>
        <MemoryRouter>{ui}</MemoryRouter>
        <Toaster />
      </AuthProvider>
    </QueryClientProvider>,
  )
}

describe('Формы входа и регистрации при неподтверждённом email', () => {
  it('на форме входа предлагает отправить письмо повторно', async () => {
    const user = userEvent.setup()
    let resendBody: unknown = null
    server.use(
      http.post(`${API}/auth/login`, () =>
        HttpResponse.json(
          {
            error: {
              code: 'email_not_confirmed',
              message: 'Подтвердите email, чтобы продолжить',
              details: null,
            },
          },
          { status: 403 },
        ),
      ),
      http.post(`${API}/auth/resend-confirmation`, async ({ request }) => {
        resendBody = await request.json()
        return HttpResponse.json({ status: 'sent', email: 'pending@example.com' })
      }),
    )

    renderWithProviders(<LoginForm />)

    await user.type(screen.getByLabelText('Email'), 'pending@example.com')
    await user.type(screen.getByLabelText('Пароль'), 'password123')
    await user.click(screen.getByRole('button', { name: 'Войти' }))

    expect(await screen.findByText('Подтвердите email, чтобы продолжить')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Отправить письмо повторно' }))

    expect(
      await screen.findByText(/Письмо отправлено на pending@example\.com/),
    ).toBeInTheDocument()
    expect(resendBody).toEqual({ email: 'pending@example.com' })
  })

  it('после регистрации показывает проверку почты и не входит автоматически', async () => {
    const user = userEvent.setup()
    let loginCalls = 0
    let resendBody: unknown = null
    server.use(
      http.post(`${API}/auth/register`, () =>
        HttpResponse.json(
          {
            id: 'u-1',
            email: 'new@example.com',
            full_name: 'Новый',
            is_superadmin: false,
            is_email_confirmed: false,
          },
          { status: 201 },
        ),
      ),
      http.post(`${API}/auth/login`, () => {
        loginCalls += 1
        return HttpResponse.json(
          {
            error: {
              code: 'email_not_confirmed',
              message: 'Подтвердите email, чтобы продолжить',
              details: null,
            },
          },
          { status: 403 },
        )
      }),
      http.post(`${API}/auth/resend-confirmation`, async ({ request }) => {
        resendBody = await request.json()
        return HttpResponse.json({ status: 'sent', email: 'new@example.com' })
      }),
    )

    renderWithProviders(<RegisterForm />)

    await user.type(screen.getByLabelText('Email'), 'new@example.com')
    await user.type(screen.getByLabelText('Как вас зовут'), 'Новый')
    await user.type(screen.getByLabelText('Пароль'), 'password123')
    await user.type(screen.getByLabelText('Повторите пароль'), 'password123')
    await user.click(screen.getByRole('button', { name: 'Создать аккаунт' }))

    expect(await screen.findByText('Проверьте почту')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Войти' })).toHaveAttribute('href', '/login')
    expect(loginCalls).toBe(0)

    await user.click(screen.getByRole('button', { name: 'Отправить письмо повторно' }))

    expect(await screen.findByText(/Письмо отправлено на new@example\.com/)).toBeInTheDocument()
    expect(resendBody).toEqual({ email: 'new@example.com' })
  })
})
