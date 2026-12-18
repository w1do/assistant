import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { http, HttpResponse } from 'msw'
import { setupServer } from 'msw/node'
import { afterAll, afterEach, beforeAll, describe, expect, it } from 'vitest'

import type { Assistant } from '@/entities/assistant'

import { ApiAccessPanel } from './api-access-panel'

const API = 'http://localhost:8000/api/v1'
const FULL_KEY = 'ak_live_1234567890abcdef'

interface ApiKeyDto {
  id: string
  masked: string
  prefix: string
  last4: string
  scopes: string[]
  is_active: boolean
  created_at: string
  revoked_at: string | null
  last_used_at: string | null
  key?: string
}

let keys: ApiKeyDto[] = []
let lastCreateBody: unknown = null

const ASSISTANT: Assistant = {
  id: 'a-1',
  workspaceId: 'w-1',
  name: 'Ассистент',
  avatarUrl: null,
  telegramBotId: null,
  botTokenMasked: null,
  botUsername: null,
  adminIds: [],
  systemPrompt: '',
  tone: 'neutral',
  language: 'ru',
  strictMode: true,
  topicScope: null,
  blockedTopics: [],
  isActive: true,
  webhookStatus: 'none',
  webhookError: null,
  reactivationEnabled: false,
  reactivationDays: null,
  reactivationText: null,
  apiEnabled: true,
  documentsCount: null,
  createdAt: '2026-03-01T10:00:00Z',
  updatedAt: '2026-03-01T10:00:00Z',
}

const ASSISTANT_DTO = {
  id: 'a-1',
  workspace_id: 'w-1',
  name: 'Ассистент',
  avatar_url: null,
  telegram_bot_id: null,
  bot_token_masked: null,
  bot_username: null,
  admin_ids: [],
  system_prompt: '',
  tone: 'neutral',
  language: 'ru',
  is_active: true,
  webhook_status: 'none',
  webhook_error: null,
  reactivation_enabled: false,
  reactivation_days: null,
  reactivation_text: null,
  api_enabled: true,
  documents_count: null,
  created_at: '2026-03-01T10:00:00Z',
  updated_at: '2026-03-01T10:00:00Z',
}

const server = setupServer(
  http.get(`${API}/workspaces/w-1/assistants/a-1/api-keys`, () => HttpResponse.json(keys)),
  http.post(`${API}/workspaces/w-1/assistants/a-1/api-keys`, async ({ request }) => {
    const body = (await request.json().catch(() => null)) as { scopes?: string[] } | null
    lastCreateBody = body
    const created: ApiKeyDto = {
      id: 'k-1',
      masked: 'ak_live_…cdef',
      prefix: 'ak_live',
      last4: 'cdef',
      scopes: body?.scopes ?? ['query', 'tasks', 'task_status', 'modules'],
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
  lastCreateBody = null
})
afterAll(() => server.close())

function renderPanel(assistant: Assistant = ASSISTANT) {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  })

  render(
    <QueryClientProvider client={queryClient}>
      <ApiAccessPanel assistant={assistant} canManage />
    </QueryClientProvider>,
  )

  return queryClient
}

describe('ApiAccessPanel: показ ключа один раз', () => {
  it('показывает полный ключ в диалоге и забывает его после закрытия', async () => {
    const user = userEvent.setup()
    const queryClient = renderPanel()

    expect(await screen.findByText('Ключ ещё не выпущен')).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Создать ключ' }))
    expect(await screen.findByRole('checkbox', { name: 'Запросы к ассистенту' })).toBeChecked()
    await user.click(screen.getByRole('button', { name: 'Создать' }))

    expect(await screen.findByText(FULL_KEY)).toBeInTheDocument()
    expect(lastCreateBody).toEqual({
      scopes: ['query', 'tasks', 'task_status', 'modules'],
    })

    await user.click(screen.getByRole('button', { name: 'Скопировать ключ' }))
    expect(await navigator.clipboard.readText()).toBe(FULL_KEY)

    await user.click(screen.getByRole('button', { name: 'Понятно' }))

    await waitFor(() => {
      expect(screen.queryByText(FULL_KEY)).not.toBeInTheDocument()
    })
    expect((await screen.findAllByText('ak_live_…cdef')).length).toBeGreaterThan(0)
    expect(screen.getByRole('button', { name: 'Перевыпустить' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Создать ключ' })).not.toBeInTheDocument()

    const mutationCache = JSON.stringify(
      queryClient.getMutationCache().getAll().map((mutation) => mutation.state),
    )
    const queryCache = JSON.stringify(queryClient.getQueryCache().getAll())
    expect(mutationCache).not.toContain(FULL_KEY)
    expect(queryCache).not.toContain(FULL_KEY)
  })

  it('создаёт ключ только с выбранными правами', async () => {
    const user = userEvent.setup()
    renderPanel()

    expect(await screen.findByText('Ключ ещё не выпущен')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Создать ключ' }))
    await user.click(await screen.findByRole('checkbox', { name: 'Модули' }))
    await user.click(screen.getByRole('button', { name: 'Создать' }))

    expect(await screen.findByText(FULL_KEY)).toBeInTheDocument()
    expect(lastCreateBody).toEqual({ scopes: ['query', 'tasks', 'task_status'] })

    await user.click(screen.getByRole('button', { name: 'Понятно' }))
    expect((await screen.findAllByText('Запросы к ассистенту')).length).toBeGreaterThan(0)
    expect(screen.getByText('Создание задач')).toBeInTheDocument()
    expect(screen.getByText('Статус задач')).toBeInTheDocument()
    expect(screen.queryByText('Модули')).not.toBeInTheDocument()
  })
})

describe('ApiAccessPanel: доступ к API', () => {
  it('не блокирует переключатель у ассистента без Telegram', async () => {
    renderPanel({ ...ASSISTANT, isActive: false })

    expect(await screen.findByRole('switch', { name: 'API включён' })).toBeEnabled()
  })

  it('выключает API только после подтверждения', async () => {
    const user = userEvent.setup()
    let payload: unknown = null

    server.use(
      http.patch(`${API}/workspaces/w-1/assistants/a-1`, async ({ request }) => {
        payload = await request.json()
        return HttpResponse.json({ ...ASSISTANT_DTO, api_enabled: false })
      }),
    )

    renderPanel()

    await user.click(screen.getByRole('switch', { name: 'API включён' }))

    expect(await screen.findByText('Выключить API?')).toBeInTheDocument()
    expect(payload).toBeNull()

    await user.click(screen.getByRole('button', { name: 'Выключить' }))

    await waitFor(() => {
      expect(payload).toEqual({ api_enabled: false })
    })
    await waitFor(() => {
      expect(screen.queryByText('Выключить API?')).not.toBeInTheDocument()
    })
  })

  it('перевыпускает ключ с выбранными правами', async () => {
    const user = userEvent.setup()
    keys = [
      {
        id: 'k-1',
        masked: 'ak_live_…cdef',
        prefix: 'ak_live',
        last4: 'cdef',
        scopes: ['query', 'modules'],
        is_active: true,
        created_at: '2026-03-01T10:00:00Z',
        revoked_at: null,
        last_used_at: null,
      },
    ]
    let rotateBody: unknown = null
    server.use(
      http.post(`${API}/workspaces/w-1/assistants/a-1/api-keys/rotate`, async ({ request }) => {
        rotateBody = await request.json().catch(() => null)
        const scopes = (rotateBody as { scopes?: string[] } | null)?.scopes ?? ['query', 'modules']
        const created: ApiKeyDto = {
          id: 'k-2',
          masked: 'ak_live_…cdef',
          prefix: 'ak_live',
          last4: 'cdef',
          scopes,
          is_active: true,
          created_at: '2026-03-02T10:00:00Z',
          revoked_at: null,
          last_used_at: null,
          key: FULL_KEY,
        }
        keys = [created]
        return HttpResponse.json(created, { status: 201 })
      }),
    )

    renderPanel()

    await user.click(await screen.findByRole('button', { name: 'Перевыпустить' }))
    expect(await screen.findByRole('checkbox', { name: 'Запросы к ассистенту' })).toBeChecked()
    expect(screen.getByRole('checkbox', { name: 'Модули' })).toBeChecked()
    expect(screen.getByRole('checkbox', { name: 'Создание задач' })).not.toBeChecked()

    await user.click(screen.getByRole('checkbox', { name: 'Создание задач' }))
    await user.click(screen.getByRole('button', { name: 'Перевыпустить ключ' }))

    expect(await screen.findByText(FULL_KEY)).toBeInTheDocument()
    expect(rotateBody).toEqual({ scopes: ['query', 'tasks', 'modules'] })
  })
})
