import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { renderHook, waitFor } from '@testing-library/react'
import { http, HttpResponse } from 'msw'
import { setupServer } from 'msw/node'
import type { ReactNode } from 'react'
import { afterAll, afterEach, beforeAll, describe, expect, it } from 'vitest'

import {
  scenarioKeys,
  useApplyScenario,
  useDeleteScenario,
  useGenerateScenario,
  useScenarioTemplates,
  useUpdateScenarioTriggers,
} from './hooks'

const API = 'http://localhost:8000/api/v1'

const server = setupServer()

beforeAll(() => server.listen())
afterEach(() => server.resetHandlers())
afterAll(() => server.close())

const GRAPH_DTO = {
  nodes: [
    {
      id: 'start',
      type: 'message',
      text: 'Здравствуйте!',
      buttons: [],
      action: { kind: 'none' },
      position: { x: 0, y: 0 },
    },
  ],
  edges: [],
  meta: { schema_version: '1', start_node_id: 'start', fallback_node_id: null },
}

const SCENARIO_DTO = {
  id: 's1',
  workspace_id: 'w1',
  name: 'Приветствие',
  status: 'draft',
  current_version: 0,
  priority: 0,
  is_read_only: false,
  created_at: '2026-01-01T00:00:00Z',
  updated_at: '2026-01-01T00:00:00Z',
}

function createQueryClient() {
  return new QueryClient({ defaultOptions: { queries: { retry: false } } })
}

function createWrapper(queryClient: QueryClient) {
  return function Wrapper({ children }: { children: ReactNode }) {
    return <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
  }
}

describe('хуки AI-генерации сценариев', () => {
  it('загружает каталог заготовок с промптом и графом', async () => {
    server.use(
      http.get(`${API}/workspaces/w1/scenarios/templates`, () =>
        HttpResponse.json([
          {
            id: 'greeting',
            title: 'Приветствие',
            description: 'Знакомство с кнопками',
            prompt: 'Поздоровайся и предложи кнопки',
            graph: GRAPH_DTO,
          },
        ]),
      ),
    )

    const queryClient = createQueryClient()
    const { result } = renderHook(() => useScenarioTemplates('w1'), {
      wrapper: createWrapper(queryClient),
    })

    await waitFor(() => expect(result.current.isSuccess).toBe(true))
    expect(result.current.data?.[0]).toMatchObject({
      id: 'greeting',
      title: 'Приветствие',
      prompt: 'Поздоровайся и предложи кнопки',
    })
    expect(result.current.data?.[0].graph.nodes[0].id).toBe('start')
  })

  it('отправляет промпт и разбирает ответ генерации с предупреждениями и попытками', async () => {
    let receivedBody: unknown = null
    server.use(
      http.post(`${API}/workspaces/w1/scenarios/generate`, async ({ request }) => {
        receivedBody = await request.json()
        return HttpResponse.json(
          {
            scenario: SCENARIO_DTO,
            draft_graph: GRAPH_DTO,
            warnings: [
              {
                code: 'empty_text',
                message: 'У ноды «start» пустой текст ответа',
                node_id: 'start',
                edge_id: null,
              },
            ],
            attempts: 2,
          },
          { status: 201 },
        )
      }),
    )

    const queryClient = createQueryClient()
    queryClient.setQueryData(scenarioKeys.list('w1'), [])
    const { result } = renderHook(() => useGenerateScenario('w1'), {
      wrapper: createWrapper(queryClient),
    })

    const generated = await result.current.mutateAsync('Сценарий записи в автосервис')

    expect(receivedBody).toEqual({ prompt: 'Сценарий записи в автосервис' })
    expect(generated.scenario).toMatchObject({ id: 's1', name: 'Приветствие', isReadOnly: false })
    expect(generated.draftGraph.nodes[0].text).toBe('Здравствуйте!')
    expect(generated.warnings).toHaveLength(1)
    expect(generated.attempts).toBe(2)
    expect(queryClient.getQueryState(scenarioKeys.list('w1'))?.isInvalidated).toBe(true)
  })

  it('применяет черновик к выбранному ассистенту и обновляет активации бота', async () => {
    let receivedBody: unknown = null
    server.use(
      http.post(`${API}/workspaces/w1/scenarios/s1/apply`, async ({ request }) => {
        receivedBody = await request.json()
        return HttpResponse.json({
          scenario: {
            ...SCENARIO_DTO,
            is_read_only: false,
            draft_graph: GRAPH_DTO,
            active_graph: null,
            validation: [],
          },
          activation: {
            id: 'a1',
            workspace_id: 'w1',
            assistant_id: 'as1',
            scenario_id: 's1',
            scenario_name: 'Приветствие',
            scenario_status: 'draft',
            position: 0,
            is_enabled: true,
            created_at: '2026-01-01T00:00:00Z',
          },
        })
      }),
    )

    const queryClient = createQueryClient()
    const activationsKey = scenarioKeys.activations('w1', 'as1')
    queryClient.setQueryData(activationsKey, [])
    const { result } = renderHook(() => useApplyScenario('w1', 's1'), {
      wrapper: createWrapper(queryClient),
    })

    const applied = await result.current.mutateAsync('as1')

    expect(receivedBody).toEqual({ assistant_id: 'as1' })
    expect(applied.activation).toMatchObject({ assistantId: 'as1', isEnabled: true })
    expect(queryClient.getQueryData(scenarioKeys.detail('w1', 's1'))).toMatchObject({
      id: 's1',
      draftGraph: { nodes: [{ id: 'start' }] },
    })
    expect(queryClient.getQueryState(activationsKey)?.isInvalidated).toBe(true)
  })
})

describe('хуки триггеров и удаления сценариев', () => {
  it('сохраняет триггеры через PATCH сценария и обновляет карточку и список', async () => {
    const bodies: unknown[] = []
    server.use(
      http.patch(`${API}/workspaces/w1/scenarios/s1`, async ({ request }) => {
        bodies.push(await request.json())
        return HttpResponse.json({
          ...SCENARIO_DTO,
          triggers: ['привет'],
          draft_graph: GRAPH_DTO,
          active_graph: null,
          validation: [],
        })
      }),
    )

    const queryClient = createQueryClient()
    queryClient.setQueryData(scenarioKeys.list('w1'), [])
    const { result } = renderHook(() => useUpdateScenarioTriggers('w1', 's1'), {
      wrapper: createWrapper(queryClient),
    })

    await result.current.mutateAsync([' Привет ', 'привет'])

    expect(bodies).toEqual([{ triggers: ['привет'] }])
    expect(queryClient.getQueryData(scenarioKeys.detail('w1', 's1'))).toMatchObject({
      triggers: ['привет'],
    })
    expect(queryClient.getQueryState(scenarioKeys.list('w1'))?.isInvalidated).toBe(true)
  })

  it('удаляет сценарий и сбрасывает его карточку и активации у ботов', async () => {
    let deleted = false
    server.use(
      http.delete(`${API}/workspaces/w1/scenarios/s1`, () => {
        deleted = true
        return new HttpResponse(null, { status: 204 })
      }),
    )

    const queryClient = createQueryClient()
    const detailKey = scenarioKeys.detail('w1', 's1')
    const listKey = scenarioKeys.list('w1')
    const activationsKey = scenarioKeys.activations('w1', 'as1')
    queryClient.setQueryData(detailKey, { id: 's1' })
    queryClient.setQueryData(listKey, [])
    queryClient.setQueryData(activationsKey, [])

    const { result } = renderHook(() => useDeleteScenario('w1'), {
      wrapper: createWrapper(queryClient),
    })

    await result.current.mutateAsync('s1')

    expect(deleted).toBe(true)
    expect(queryClient.getQueryData(detailKey)).toBeUndefined()
    expect(queryClient.getQueryState(listKey)?.isInvalidated).toBe(true)
    expect(queryClient.getQueryState(activationsKey)?.isInvalidated).toBe(true)
  })
})
