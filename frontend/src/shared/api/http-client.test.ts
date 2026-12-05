import { http, HttpResponse } from 'msw'
import { setupServer } from 'msw/node'
import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest'

import { clearAccessToken, getAccessToken, onUnauthorized, setAccessToken } from './access-token'
import { request } from './http-client'

const API = 'http://localhost:8000/api/v1'

const server = setupServer()

beforeAll(() => server.listen({ onUnhandledFrame: 'error' }))
afterEach(() => {
  server.resetHandlers()
  clearAccessToken()
})
afterAll(() => server.close())

describe('http-client refresh retry', () => {
  beforeEach(() => {
    setAccessToken('expired-token')
  })

  it('повторяет запрос после 401 и обновляет access-токен', async () => {
    let workspacesCalls = 0
    let refreshCalls = 0

    server.use(
      http.post(`${API}/auth/refresh`, () => {
        refreshCalls += 1
        return HttpResponse.json({
          access_token: 'fresh-token',
          token_type: 'bearer',
          expires_in: 900,
          user: {
            id: 'u-1',
            email: 'anna@company.ru',
            full_name: 'Анна Смирнова',
            is_superadmin: false,
          },
        })
      }),
      http.get(`${API}/workspaces`, ({ request: workspaceRequest }) => {
        workspacesCalls += 1
        if (workspaceRequest.headers.get('authorization') !== 'Bearer fresh-token') {
          return HttpResponse.json(
            { error: { code: 'unauthorized', message: 'Сессия истекла', details: null } },
            { status: 401 },
          )
        }
        return HttpResponse.json([
          {
            id: 'w-1',
            name: 'Проект',
            slug: 'proekt',
            role: 'owner',
            created_at: '2026-01-01T00:00:00Z',
          },
        ])
      }),
    )

    const result = await request<{ id: string }[]>('/workspaces')

    expect(result).toHaveLength(1)
    expect(workspacesCalls).toBe(2)
    expect(refreshCalls).toBe(1)
    expect(getAccessToken()).toBe('fresh-token')
  })

  it('выполняет единый refresh при параллельных 401', async () => {
    let refreshCalls = 0

    server.use(
      http.post(`${API}/auth/refresh`, async () => {
        refreshCalls += 1
        await new Promise((resolve) => setTimeout(resolve, 10))
        return HttpResponse.json({ access_token: 'fresh-token' })
      }),
      http.get(`${API}/workspaces`, ({ request: workspaceRequest }) => {
        if (workspaceRequest.headers.get('authorization') !== 'Bearer fresh-token') {
          return HttpResponse.json(
            { error: { code: 'unauthorized', message: 'Сессия истекла', details: null } },
            { status: 401 },
          )
        }
        return HttpResponse.json([])
      }),
      http.get(`${API}/auth/me`, ({ request: meRequest }) => {
        if (meRequest.headers.get('authorization') !== 'Bearer fresh-token') {
          return HttpResponse.json(
            { error: { code: 'unauthorized', message: 'Сессия истекла', details: null } },
            { status: 401 },
          )
        }
        return HttpResponse.json({ id: 'u-1' })
      }),
    )

    await Promise.all([request('/workspaces'), request('/auth/me')])

    expect(refreshCalls).toBe(1)
  })

  it('сбрасывает сессию и уведомляет при неудачном refresh', async () => {
    const unauthorizedListener = vi.fn()
    const unsubscribe = onUnauthorized(unauthorizedListener)

    server.use(
      http.post(`${API}/auth/refresh`, () =>
        HttpResponse.json(
          {
            error: {
              code: 'invalid_refresh_token',
              message: 'Сессия не найдена',
              details: null,
            },
          },
          { status: 401 },
        ),
      ),
      http.get(`${API}/workspaces`, () =>
        HttpResponse.json(
          { error: { code: 'unauthorized', message: 'Сессия истекла', details: null } },
          { status: 401 },
        ),
      ),
    )

    await expect(request('/workspaces')).rejects.toMatchObject({
      status: 401,
      code: 'unauthorized',
    })
    expect(unauthorizedListener).toHaveBeenCalledTimes(1)
    expect(getAccessToken()).toBeNull()

    unsubscribe()
  })
})
