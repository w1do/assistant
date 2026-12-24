import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { http, HttpResponse } from 'msw'
import { setupServer } from 'msw/node'
import { afterAll, afterEach, beforeAll, describe, expect, it, vi } from 'vitest'

import type { WorkspaceDetails } from '@/entities/workspace'
import { Toaster } from '@/shared/ui/sonner'

import { useWorkspace } from '../hooks'
import { WorkspaceSettingsForm } from './workspace-settings-form'

const API = 'http://localhost:8000/api/v1'
const WORKSPACE_URL = `${API}/workspaces/w1`
const REINDEX_URL = `${API}/workspaces/w1/knowledge/reindex`

const WORKSPACE: WorkspaceDetails = {
  id: 'w1',
  name: 'Салон красоты',
  slug: 'salon',
  role: 'owner',
  createdAt: '2026-01-01T00:00:00Z',
  llmApiKeyMasked: 'sk-...7f2a',
  llmChatBaseUrl: null,
  llmChatModel: null,
  llmChatApiKeyMasked: null,
  llmEmbeddingProvider: null,
  llmEmbeddingBaseUrl: null,
  llmEmbeddingModel: null,
  llmEmbeddingApiKeyMasked: null,
  llmDefaults: {
    chatBaseUrl: 'https://api.opencode.ai/v1',
    chatModel: 'gpt-4o-mini',
    embeddingProvider: 'openai',
    embeddingBaseUrl: 'https://api.opencode.ai/v1',
    embeddingModel: 'text-embedding-3-small',
  },
  embeddingIndexModel: 'text-embedding-3-small',
  embeddingIndexDim: 1536,
  embeddingReindexRequired: false,
  updatedAt: '2026-01-01T00:00:00Z',
}

const WORKSPACE_DTO = {
  id: 'w1',
  name: 'Салон красоты',
  slug: 'salon',
  role: 'owner',
  created_at: '2026-01-01T00:00:00Z',
  llm_api_key_masked: 'sk-...7f2a',
  llm_defaults: {
    chat_base_url: 'https://api.opencode.ai/v1',
    chat_model: 'gpt-4o-mini',
    embedding_provider: 'openai',
    embedding_base_url: 'https://api.opencode.ai/v1',
    embedding_model: 'text-embedding-3-small',
  },
  embedding_index_model: 'text-embedding-3-small',
  embedding_index_dim: 1536,
  embedding_reindex_required: false,
  updated_at: '2026-01-01T00:00:00Z',
}

const server = setupServer()

beforeAll(() => {
  server.listen({ onUnhandledFrame: 'error' })
  // Radix Select в jsdom требует методы pointer capture.
  Element.prototype.hasPointerCapture = vi.fn(() => false)
  Element.prototype.releasePointerCapture = vi.fn()
  Element.prototype.setPointerCapture = vi.fn()
})
afterEach(() => server.resetHandlers())
afterAll(() => server.close())

function renderForm(workspace: WorkspaceDetails = WORKSPACE, canManage = true) {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  })

  render(
    <QueryClientProvider client={queryClient}>
      <WorkspaceSettingsForm workspace={workspace} canManage={canManage} />
      <Toaster />
    </QueryClientProvider>,
  )

  return { queryClient }
}

function chatGroup() {
  return within(screen.getByRole('group', { name: 'Модель ответов' }))
}

function embeddingGroup() {
  return within(screen.getByRole('group', { name: 'Модель эмбеддингов' }))
}

function mockPatch(onPayload: (payload: Record<string, unknown>) => void) {
  return http.patch(WORKSPACE_URL, async ({ request }) => {
    onPayload((await request.json()) as Record<string, unknown>)
    return HttpResponse.json(WORKSPACE_DTO)
  })
}

describe('WorkspaceSettingsForm · блок «Модели ИИ»', () => {
  it('рендерит секции моделей с подсказками платформы и размерностью индекса', () => {
    renderForm()

    expect(screen.getByText('Модели ИИ')).toBeInTheDocument()

    const chat = chatGroup()
    expect(chat.getByLabelText('Base URL')).toHaveAttribute(
      'placeholder',
      'По умолчанию: https://api.opencode.ai/v1',
    )
    expect(chat.getByLabelText('Модель')).toHaveAttribute(
      'placeholder',
      'По умолчанию: gpt-4o-mini',
    )
    expect(chat.getByLabelText('API-ключ')).toHaveAttribute('type', 'password')

    const embedding = embeddingGroup()
    expect(embedding.getByLabelText('Провайдер')).toHaveTextContent('OpenAI-совместимый')
    expect(embedding.getByLabelText('Модель')).toHaveAttribute(
      'placeholder',
      'По умолчанию: text-embedding-3-small',
    )
    expect(embedding.getByText(/размерность 1536/)).toBeInTheDocument()

    expect(screen.queryByText('Нужна переиндексация базы знаний')).not.toBeInTheDocument()
  })

  it('отправляет только изменённые поля', async () => {
    let payload: Record<string, unknown> | null = null
    server.use(mockPatch((body) => (payload = body)))

    const user = userEvent.setup()
    renderForm()

    await user.type(chatGroup().getByLabelText('Модель'), 'gpt-5')
    await user.click(screen.getByRole('button', { name: /Сохранить изменения/ }))

    await waitFor(() => expect(payload).not.toBeNull())
    expect(payload).toEqual({ llm_chat_model: 'gpt-5' })
  })

  it('отправляет пустую строку при очистке переопределения модели', async () => {
    let payload: Record<string, unknown> | null = null
    server.use(mockPatch((body) => (payload = body)))

    const user = userEvent.setup()
    renderForm({ ...WORKSPACE, llmChatModel: 'custom-model' })

    const model = chatGroup().getByLabelText('Модель')
    expect(model).toHaveValue('custom-model')
    await user.clear(model)
    await user.click(screen.getByRole('button', { name: /Сохранить изменения/ }))

    await waitFor(() => expect(payload).not.toBeNull())
    expect(payload).toEqual({ llm_chat_model: '' })
  })

  it('сбрасывает ключ пустой строкой, если поле меняли и очистили', async () => {
    let payload: Record<string, unknown> | null = null
    server.use(mockPatch((body) => (payload = body)))

    const user = userEvent.setup()
    renderForm({ ...WORKSPACE, llmChatApiKeyMasked: 'sk-...aaaa' })

    const key = chatGroup().getByLabelText('API-ключ')
    await user.type(key, 'sk-new')
    await user.clear(key)
    await user.click(screen.getByRole('button', { name: /Сохранить изменения/ }))

    await waitFor(() => expect(payload).not.toBeNull())
    expect(payload).toEqual({ llm_chat_api_key: '' })
  })

  it('отправляет выбранный провайдер эмбеддингов', async () => {
    let payload: Record<string, unknown> | null = null
    server.use(mockPatch((body) => (payload = body)))

    const user = userEvent.setup()
    renderForm()

    await user.click(embeddingGroup().getByLabelText('Провайдер'))
    await user.click(await screen.findByRole('option', { name: 'Ollama' }))
    await user.click(screen.getByRole('button', { name: /Сохранить изменения/ }))

    await waitFor(() => expect(payload).not.toBeNull())
    expect(payload).toEqual({ llm_embedding_provider: 'ollama' })
  })

  it('показывает сообщение сервера при 422 validation_failed', async () => {
    server.use(
      http.patch(WORKSPACE_URL, () =>
        HttpResponse.json(
          {
            error: {
              code: 'validation_failed',
              message: 'Приватные и локальные адреса запрещены в URL LLM',
            },
          },
          { status: 422 },
        ),
      ),
    )

    const user = userEvent.setup()
    renderForm()

    await user.type(chatGroup().getByLabelText('Base URL'), 'http://10.0.0.1/v1')
    await user.click(screen.getByRole('button', { name: /Сохранить изменения/ }))

    expect(
      await screen.findByText('Приватные и локальные адреса запрещены в URL LLM'),
    ).toBeInTheDocument()
  })

  it('предупреждает о переиндексации при локальной смене полей эмбеддингов', async () => {
    const user = userEvent.setup()
    renderForm()

    expect(
      screen.queryByText(/После сохранения настроек понадобится переиндексация/),
    ).not.toBeInTheDocument()

    await user.type(embeddingGroup().getByLabelText('Модель'), 'bge-m3')

    expect(
      screen.getByText(/После сохранения настроек понадобится переиндексация/),
    ).toBeInTheDocument()
  })
})

describe('WorkspaceSettingsForm · переиндексация', () => {
  function WorkspaceProbe() {
    const { data } = useWorkspace('w1')
    return <span data-testid="workspace-probe">{data?.name ?? '…'}</span>
  }

  it('показывает предупреждение и ставит документы в очередь после подтверждения', async () => {
    let reindexCalls = 0
    let workspaceGets = 0
    server.use(
      http.get(WORKSPACE_URL, () => {
        workspaceGets += 1
        return HttpResponse.json({ ...WORKSPACE_DTO, embedding_reindex_required: true })
      }),
      http.post(REINDEX_URL, () => {
        reindexCalls += 1
        return HttpResponse.json({ queued: 3 }, { status: 202 })
      }),
    )

    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
    })
    const user = userEvent.setup()
    render(
      <QueryClientProvider client={queryClient}>
        <WorkspaceSettingsForm
          workspace={{ ...WORKSPACE, embeddingReindexRequired: true }}
          canManage
        />
        <WorkspaceProbe />
        <Toaster />
      </QueryClientProvider>,
    )

    expect(screen.getByText('Нужна переиндексация базы знаний')).toBeInTheDocument()
    expect(screen.getByText(/база знаний проиндексирована другой моделью/)).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Переиндексировать базу знаний' }))
    const dialog = await screen.findByRole('dialog')
    await user.click(within(dialog).getByRole('button', { name: 'Переиндексировать' }))

    expect(await screen.findByText('Поставлено в очередь: 3')).toBeInTheDocument()
    expect(reindexCalls).toBe(1)
    await waitFor(() => expect(workspaceGets).toBeGreaterThanOrEqual(2))
  })

  it('не показывает кнопку переиндексации редактору', () => {
    renderForm({ ...WORKSPACE, embeddingReindexRequired: true }, false)

    expect(screen.getByText('Нужна переиндексация базы знаний')).toBeInTheDocument()
    expect(
      screen.queryByRole('button', { name: 'Переиндексировать базу знаний' }),
    ).not.toBeInTheDocument()
  })
})

describe('WorkspaceSettingsForm · роль «Редактор»', () => {
  it('оставляет поля только для чтения', () => {
    renderForm(WORKSPACE, false)

    expect(screen.getByLabelText('Название проекта')).toBeDisabled()
    expect(chatGroup().getByLabelText('Base URL')).toBeDisabled()
    expect(chatGroup().getByLabelText('Модель')).toBeDisabled()
    expect(chatGroup().getByLabelText('API-ключ')).toBeDisabled()
    expect(embeddingGroup().getByLabelText('Провайдер')).toBeDisabled()
    expect(embeddingGroup().getByLabelText('Base URL')).toBeDisabled()
    expect(embeddingGroup().getByLabelText('Модель')).toBeDisabled()
    expect(embeddingGroup().getByLabelText('API-ключ')).toBeDisabled()
    expect(screen.getByRole('button', { name: /Сохранить изменения/ })).toBeDisabled()
    expect(screen.getByText(/Ваша роль — «Редактор»/)).toBeInTheDocument()
  })
})
