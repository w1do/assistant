import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { http, HttpResponse } from 'msw'
import { setupServer } from 'msw/node'
import { afterAll, afterEach, beforeAll, describe, expect, it } from 'vitest'

import { ExternalKnowledgeSection } from './external-knowledge-section'

const API = 'http://localhost:8000/api/v1'
const SETTINGS_URL = `${API}/workspaces/w-1/assistants/a-1/external-knowledge`
const CHECK_URL = `${SETTINGS_URL}/check`

const BASE_SETTINGS = {
  enabled: true,
  url: 'https://rag.w1do.ru/api/v1',
  project_id: 'proj-1',
  api_key_masked: 'sk-***abc',
}

const EMPTY_SETTINGS = {
  enabled: false,
  url: null,
  project_id: null,
  api_key_masked: null,
}

interface SettingsDto {
  enabled: boolean
  url: string | null
  project_id: string | null
  api_key_masked: string | null
}

const server = setupServer()

beforeAll(() => server.listen())
afterEach(() => server.resetHandlers())
afterAll(() => server.close())

function renderSection(canManage = true) {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  })

  return render(
    <QueryClientProvider client={queryClient}>
      <ExternalKnowledgeSection workspaceId="w-1" assistantId="a-1" canManage={canManage} />
    </QueryClientProvider>,
  )
}

describe('ExternalKnowledgeSection', () => {
  it('загружает настройки и показывает маску ключа, не раскрывая значение', async () => {
    server.use(http.get(SETTINGS_URL, () => HttpResponse.json(BASE_SETTINGS)))

    renderSection()

    expect(await screen.findByLabelText('Ссылка API')).toHaveValue('https://rag.w1do.ru/api/v1')
    expect(screen.getByLabelText('Проект (project_id)')).toHaveValue('proj-1')
    expect(screen.getByLabelText('API-ключ')).toHaveValue('')
    expect(screen.getAllByText(/sk-\*\*\*abc/).length).toBeGreaterThan(0)
    expect(screen.getByRole('checkbox', { name: 'Очистить сохранённый ключ' })).toBeInTheDocument()
  })

  it('сохраняет переключение тумблера без api_key', async () => {
    let payload: Record<string, unknown> | null = null
    let current: SettingsDto = { ...BASE_SETTINGS }
    server.use(
      http.get(SETTINGS_URL, () => HttpResponse.json(current)),
      http.put(SETTINGS_URL, async ({ request }) => {
        payload = (await request.json()) as Record<string, unknown>
        current = {
          ...current,
          enabled: Boolean(payload.enabled),
          url: (payload.url as string | null) ?? null,
          project_id: (payload.project_id as string | null) ?? null,
        }
        return HttpResponse.json(current)
      }),
    )

    const user = userEvent.setup()
    renderSection()

    await user.click(
      await screen.findByRole('switch', { name: 'Включить внешнюю базу знаний' }),
    )
    await user.click(screen.getByRole('button', { name: 'Сохранить' }))

    await waitFor(() => expect(payload).not.toBeNull())
    expect(payload).toEqual({
      enabled: false,
      url: 'https://rag.w1do.ru/api/v1',
      project_id: 'proj-1',
    })
  })

  it('отправляет новый api_key и очищает поле после сохранения', async () => {
    let payload: Record<string, unknown> | null = null
    let current: SettingsDto = { ...BASE_SETTINGS }
    server.use(
      http.get(SETTINGS_URL, () => HttpResponse.json(current)),
      http.put(SETTINGS_URL, async ({ request }) => {
        payload = (await request.json()) as Record<string, unknown>
        current = {
          ...current,
          enabled: Boolean(payload.enabled),
          url: (payload.url as string | null) ?? null,
          project_id: (payload.project_id as string | null) ?? null,
          api_key_masked: payload.api_key ? 'sk-***new' : current.api_key_masked,
        }
        return HttpResponse.json(current)
      }),
    )

    const user = userEvent.setup()
    renderSection()

    const keyInput = await screen.findByLabelText('API-ключ')
    await user.type(keyInput, 'sk-new-secret')
    await user.click(screen.getByRole('button', { name: 'Сохранить' }))

    await waitFor(() => expect(payload).not.toBeNull())
    expect(payload).toEqual({
      enabled: true,
      url: 'https://rag.w1do.ru/api/v1',
      project_id: 'proj-1',
      api_key: 'sk-new-secret',
    })
    expect(payload).not.toHaveProperty('clear_api_key')
    await waitFor(() => expect(screen.getByLabelText('API-ключ')).toHaveValue(''))
  })

  it('отправляет clear_api_key по галке и не отправляет api_key', async () => {
    let payload: Record<string, unknown> | null = null
    let current: SettingsDto = { ...BASE_SETTINGS }
    server.use(
      http.get(SETTINGS_URL, () => HttpResponse.json(current)),
      http.put(SETTINGS_URL, async ({ request }) => {
        payload = (await request.json()) as Record<string, unknown>
        current = {
          ...current,
          enabled: Boolean(payload.enabled),
          url: (payload.url as string | null) ?? null,
          project_id: (payload.project_id as string | null) ?? null,
          api_key_masked: payload.clear_api_key ? null : current.api_key_masked,
        }
        return HttpResponse.json(current)
      }),
    )

    const user = userEvent.setup()
    renderSection()

    await user.click(
      await screen.findByRole('switch', { name: 'Включить внешнюю базу знаний' }),
    )
    await user.click(screen.getByRole('checkbox', { name: 'Очистить сохранённый ключ' }))
    expect(screen.getByLabelText('API-ключ')).toBeDisabled()

    await user.click(screen.getByRole('button', { name: 'Сохранить' }))

    await waitFor(() => expect(payload).not.toBeNull())
    expect(payload).toEqual({
      enabled: false,
      url: 'https://rag.w1do.ru/api/v1',
      project_id: 'proj-1',
      clear_api_key: true,
    })
    expect(payload).not.toHaveProperty('api_key')
  })

  it('требует ссылку, проект и ключ при включённой базе', async () => {
    let putRequested = false
    server.use(
      http.get(SETTINGS_URL, () => HttpResponse.json(EMPTY_SETTINGS)),
      http.put(SETTINGS_URL, () => {
        putRequested = true
        return HttpResponse.json(EMPTY_SETTINGS)
      }),
    )

    const user = userEvent.setup()
    renderSection()

    await user.click(
      await screen.findByRole('switch', { name: 'Включить внешнюю базу знаний' }),
    )
    await user.click(screen.getByRole('button', { name: 'Сохранить' }))

    expect(await screen.findByText('Укажите ссылку API')).toBeInTheDocument()
    expect(screen.getByText('Укажите проект (project_id)')).toBeInTheDocument()
    expect(screen.getByText('Введите API-ключ')).toBeInTheDocument()
    expect(putRequested).toBe(false)
  })

  it('проверяет подключение и показывает успех с сообщением', async () => {
    let checkPayload: Record<string, unknown> | null = null
    let putRequested = false
    server.use(
      http.get(SETTINGS_URL, () => HttpResponse.json(BASE_SETTINGS)),
      http.post(CHECK_URL, async ({ request }) => {
        checkPayload = (await request.json()) as Record<string, unknown>
        return HttpResponse.json({ ok: true, status: 'ok', message: 'Внешняя база отвечает' })
      }),
      http.put(SETTINGS_URL, () => {
        putRequested = true
        return HttpResponse.json(BASE_SETTINGS)
      }),
    )

    const user = userEvent.setup()
    renderSection()

    await screen.findByLabelText('Ссылка API')
    await user.click(screen.getByRole('button', { name: 'Проверить подключение' }))

    expect(await screen.findByText('Внешняя база отвечает')).toBeInTheDocument()
    expect(screen.getByText('Подключение работает')).toBeInTheDocument()
    expect(checkPayload).toEqual({
      url: 'https://rag.w1do.ru/api/v1',
      project_id: 'proj-1',
    })
    expect(checkPayload).not.toHaveProperty('api_key')
    expect(putRequested).toBe(false)
  })

  it('показывает ошибку проверки с сообщением бэкенда', async () => {
    server.use(
      http.get(SETTINGS_URL, () => HttpResponse.json(BASE_SETTINGS)),
      http.post(CHECK_URL, () =>
        HttpResponse.json({
          ok: false,
          status: 'unauthorized',
          message: 'Ключ отклонён внешней базой',
        }),
      ),
    )

    const user = userEvent.setup()
    renderSection()

    await screen.findByLabelText('Ссылка API')
    await user.click(screen.getByRole('button', { name: 'Проверить подключение' }))

    expect(await screen.findByText('Ключ отклонён внешней базой')).toBeInTheDocument()
    expect(screen.getByText('Проверка подключения не пройдена')).toBeInTheDocument()
  })

  it('расшифровывает статус проверки, если сообщение пустое', async () => {
    server.use(
      http.get(SETTINGS_URL, () => HttpResponse.json(BASE_SETTINGS)),
      http.post(CHECK_URL, () =>
        HttpResponse.json({ ok: false, status: 'invalid_url', message: '' }),
      ),
    )

    const user = userEvent.setup()
    renderSection()

    await screen.findByLabelText('Ссылка API')
    await user.click(screen.getByRole('button', { name: 'Проверить подключение' }))

    expect(await screen.findByText('Некорректная ссылка API')).toBeInTheDocument()
  })

  it('в режиме редактора поля недоступны, сохранение отключено', async () => {
    let putRequests = 0
    server.use(
      http.get(SETTINGS_URL, () => HttpResponse.json(BASE_SETTINGS)),
      http.put(SETTINGS_URL, () => {
        putRequests += 1
        return HttpResponse.json(BASE_SETTINGS)
      }),
    )

    const user = userEvent.setup()
    renderSection(false)

    expect(await screen.findByLabelText('Ссылка API')).toBeDisabled()
    expect(screen.getByLabelText('Проект (project_id)')).toBeDisabled()
    expect(screen.getByLabelText('API-ключ')).toBeDisabled()
    expect(screen.getByRole('switch', { name: 'Включить внешнюю базу знаний' })).toBeDisabled()
    expect(screen.getByRole('checkbox', { name: 'Очистить сохранённый ключ' })).toBeDisabled()
    const saveButton = screen.getByRole('button', { name: 'Сохранить' })
    expect(saveButton).toBeDisabled()

    await user.click(saveButton)

    expect(putRequests).toBe(0)
    expect(screen.getByRole('button', { name: 'Проверить подключение' })).toBeEnabled()
  })
})
