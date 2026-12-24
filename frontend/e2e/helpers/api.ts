import type { Page, Route } from '@playwright/test'

export interface MockState {
  createAssistantBody: Record<string, unknown> | null
  createBroadcastBody: Record<string, unknown> | null
  broadcasts: BroadcastDto[]
}

interface BroadcastDto {
  id: string
  assistant_id: string
  tag: string | null
  text: string
  status: string
  total: number
  sent: number
  failed: number
  blocked: number
  created_at: string
  started_at: string | null
  finished_at: string | null
}

const user = {
  id: 'u-1',
  email: 'anna@company.ru',
  full_name: 'Анна Смирнова',
  is_superadmin: false,
  is_email_confirmed: true,
}

const workspace = {
  id: 'w-1',
  name: 'Поддержка клиентов',
  slug: 'podderzhka-klientov',
  role: 'owner',
  created_at: '2026-11-20T10:00:00Z',
}

const assistant = {
  id: 'a-1',
  workspace_id: 'w-1',
  name: 'Помощник магазина',
  avatar_url: null,
  telegram_bot_id: 123456,
  bot_token_masked: '1234...7f2a',
  bot_username: 'shop_helper_bot',
  admin_ids: [123456789],
  system_prompt: 'Отвечай по базе знаний магазина.',
  tone: 'friendly',
  language: 'ru',
  is_active: true,
  webhook_status: 'ok',
  webhook_error: null,
  reactivation_enabled: false,
  reactivation_days: 7,
  reactivation_text: null,
  documents_count: 0,
  created_at: '2026-11-21T10:00:00Z',
  updated_at: '2026-11-21T10:00:00Z',
}

const botUsers = [
  {
    id: 'bu-1',
    telegram_user_id: 555000111,
    username: 'ivan',
    first_name: 'Иван',
    last_name: 'Петров',
    language_code: 'ru',
    tags: ['клиент'],
    tags_manual: ['vip'],
    is_blocked: false,
    first_seen_at: '2026-11-01T10:00:00Z',
    last_message_at: '2026-12-04T10:00:00Z',
    messages_count: 12,
  },
  {
    id: 'bu-2',
    telegram_user_id: 555000222,
    username: null,
    first_name: 'Мария',
    last_name: null,
    language_code: 'ru',
    tags: [],
    tags_manual: ['vip'],
    is_blocked: true,
    first_seen_at: '2026-11-02T10:00:00Z',
    last_message_at: '2026-11-20T10:00:00Z',
    messages_count: 3,
  },
]

const broadcastBase: Omit<BroadcastDto, 'id' | 'tag' | 'text'> = {
  assistant_id: 'a-1',
  status: 'queued',
  total: 3,
  sent: 0,
  failed: 0,
  blocked: 0,
  created_at: '2026-12-05T10:00:00Z',
  started_at: null,
  finished_at: null,
}

const leads = [
  {
    id: 'lead-1',
    workspace_id: 'w-1',
    assistant_id: 'a-1',
    bot_user_id: null,
    conversation_id: null,
    channel: 'telegram',
    external_user_id: '555000111',
    source: 'chat',
    client_name: 'Иван Петров',
    contact: '@ivan',
    service: 'Доставка',
    preferred_time: 'завтра до 12:00',
    comment: 'Нужно к открытию магазина',
    details: {},
    status: 'new',
    delivery_status: 'delivered',
    delivered_count: 1,
    delivery_errors: [],
    decided_by: null,
    created_at: '2026-12-05T10:00:00Z',
    updated_at: '2026-12-05T10:00:00Z',
    delivered_at: '2026-12-05T10:00:02Z',
  },
]

async function fulfill(route: Route, status: number, body: unknown) {
  await route.fulfill({
    status,
    contentType: 'application/json',
    body: JSON.stringify(body),
  })
}

export async function installApiMocks(page: Page): Promise<MockState> {
  let authenticated = false
  const state: MockState = {
    createAssistantBody: null,
    createBroadcastBody: null,
    broadcasts: [],
  }

  await page.route('**/api/v1/**', async (route) => {
    const request = route.request()
    const url = new URL(request.url())
    const path = url.pathname.replace('/api/v1', '')
    const method = request.method()

    if (path === '/auth/refresh') {
      if (!authenticated) {
        return fulfill(route, 401, {
          error: { code: 'unauthorized', message: 'No session', details: null },
        })
      }
      return fulfill(route, 200, {
        access_token: 'token',
        token_type: 'bearer',
        expires_in: 900,
        user,
      })
    }

    if (path === '/auth/login') {
      authenticated = true
      return fulfill(route, 200, {
        access_token: 'token',
        token_type: 'bearer',
        expires_in: 900,
        user,
      })
    }

    if (path === '/auth/me') {
      return fulfill(route, 200, {
        ...user,
        memberships: [{ workspace_id: 'w-1', workspace_name: workspace.name, role: 'owner' }],
      })
    }

    if (path === '/workspaces' && method === 'GET') {
      return fulfill(route, 200, [workspace])
    }

    if (path === '/workspaces/w-1' && method === 'GET') {
      return fulfill(route, 200, {
        ...workspace,
        llm_api_key_masked: 'sk-...7f2a',
        llm_defaults: {
          chat_base_url: 'https://api.opencode.ai/v1',
          chat_model: 'gpt-4o-mini',
          embedding_provider: 'openai',
          embedding_base_url: 'https://api.opencode.ai/v1',
          embedding_model: 'text-embedding-3-small',
        },
        embedding_reindex_required: false,
        updated_at: '2026-11-20T10:00:00Z',
      })
    }

    if (path === '/workspaces/w-1/modules' && method === 'GET') {
      return fulfill(route, 200, [])
    }

    if (path === '/workspaces/w-1/assistants' && method === 'GET') {
      return fulfill(route, 200, [assistant])
    }

    if (path === '/workspaces/w-1/assistants' && method === 'POST') {
      state.createAssistantBody = (request.postDataJSON()) as Record<string, unknown>
      return fulfill(route, 201, assistant)
    }

    if (path === '/workspaces/w-1/assistants/validate-token' && method === 'POST') {
      return fulfill(route, 200, {
        ok: true,
        bot_username: 'shop_helper_bot',
        bot_id: 123456,
        error: null,
      })
    }

    if (path === '/workspaces/w-1/assistants/a-1' && method === 'GET') {
      return fulfill(route, 200, assistant)
    }

    if (path === '/workspaces/w-1/assistants/a-1' && method === 'PATCH') {
      const payload = (request.postDataJSON()) as Record<string, unknown>
      return fulfill(route, 200, { ...assistant, ...payload })
    }

    if (path === '/workspaces/w-1/assistants/a-1/documents' && method === 'GET') {
      return fulfill(route, 200, [])
    }

    if (path === '/workspaces/w-1/assistants/a-1/test-chat' && method === 'POST') {
      return fulfill(route, 200, {
        answer: 'Доставка бесплатная при заказе от 3000 ₽.',
        sources: [{ filename: 'guide.pdf', page: 4, score: 0.82 }],
        fallback: false,
        escalated: false,
      })
    }

    if (path === '/workspaces/w-1/assistants/a-1/test-telegram' && method === 'POST') {
      return fulfill(route, 200, {
        ok: true,
        delivered_to: [123456789],
        failed: [],
      })
    }

    if (path === '/workspaces/w-1/assistants/a-1/users/tags' && method === 'GET') {
      return fulfill(route, 200, [
        { tag: 'vip', count: 3 },
        { tag: 'клиент', count: 2 },
      ])
    }

    if (path === '/workspaces/w-1/assistants/a-1/users' && method === 'GET') {
      return fulfill(route, 200, { items: botUsers, total: 3 })
    }

    if (path === '/workspaces/w-1/assistants/a-1/users/bu-1' && method === 'PATCH') {
      const payload = (request.postDataJSON()) as { tags_manual: string[] }
      return fulfill(route, 200, { ...botUsers[0], tags_manual: payload.tags_manual })
    }

    if (path === '/workspaces/w-1/assistants/a-1/users/bu-1/messages' && method === 'GET') {
      return fulfill(route, 200, [
        {
          id: 'm-1',
          role: 'user',
          content: 'Сколько стоит доставка?',
          sources: [],
          is_fallback: false,
          is_escalation: false,
          created_at: '2026-12-04T10:00:00Z',
        },
        {
          id: 'm-2',
          role: 'assistant',
          content: 'Доставка бесплатная при заказе от 3000 ₽.',
          sources: [{ filename: 'guide.pdf', page: 4, score: 0.82 }],
          is_fallback: true,
          is_escalation: false,
          created_at: '2026-12-04T10:00:05Z',
        },
      ])
    }

    if (path === '/workspaces/w-1/assistants/a-1/broadcasts' && method === 'GET') {
      return fulfill(route, 200, state.broadcasts)
    }

    if (path === '/workspaces/w-1/assistants/a-1/broadcasts' && method === 'POST') {
      state.createBroadcastBody = (request.postDataJSON()) as Record<string, unknown>
      const broadcast: BroadcastDto = {
        ...broadcastBase,
        id: 'b-1',
        tag: (state.createBroadcastBody.tag as string | null) ?? null,
        text: String(state.createBroadcastBody.text ?? ''),
      }
      state.broadcasts = [broadcast]
      return fulfill(route, 201, broadcast)
    }

    if (
      path === '/workspaces/w-1/assistants/a-1/broadcasts/b-1/cancel' &&
      method === 'POST'
    ) {
      state.broadcasts = state.broadcasts.map((broadcast) => ({
        ...broadcast,
        status: 'cancelled',
      }))
      return fulfill(route, 200, state.broadcasts[0])
    }

    if (path === '/workspaces/w-1/assistants/a-1/leads' && method === 'GET') {
      return fulfill(route, 200, leads)
    }

    if (path === '/workspaces/w-1/assistants/a-1/leads/lead-1/resend' && method === 'POST') {
      return fulfill(route, 200, leads[0])
    }

    if (path === '/workspaces/w-1/assistants/a-1/leads/lead-1' && method === 'PATCH') {
      const payload = (request.postDataJSON()) as { status: string }
      return fulfill(route, 200, { ...leads[0], status: payload.status })
    }

    return fulfill(route, 404, {
      error: { code: 'not_found', message: path, details: null },
    })
  })

  return state
}
