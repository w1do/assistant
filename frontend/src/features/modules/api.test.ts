import { http, HttpResponse } from 'msw'
import { setupServer } from 'msw/node'
import { afterAll, afterEach, beforeAll, describe, expect, it } from 'vitest'

import {
  installWorkspaceModule,
  listAssistantModules,
  listWorkspaceModules,
  uninstallWorkspaceModule,
  updateAssistantModule,
} from './api'

const API = 'http://localhost:8000/api/v1'

interface RecordedCall {
  method: string
  path: string
  body: unknown
}

const calls: RecordedCall[] = []

const server = setupServer()

beforeAll(() => server.listen())
afterEach(() => {
  server.resetHandlers()
  calls.length = 0
})
afterAll(() => server.close())

/** Запоминает метод, путь и тело запроса: контракт модулей проверяется по факту. */
async function capture(request: Request): Promise<void> {
  const text = await request.clone().text()
  calls.push({
    method: request.method,
    path: new URL(request.url).pathname.replace('/api/v1', ''),
    body: text.length > 0 ? (JSON.parse(text) as unknown) : null,
  })
}

function moduleCardDto(installedStatus: string, version: string) {
  return {
    key: 'booking',
    name: 'Записи',
    description: 'Календарь слотов и заявки на запись',
    source: 'gitlab',
    available_version: '1.2.0',
    core_api: 1,
    frontend: 'booking',
    scenario_nodes: ['booking_slot'],
    installed: {
      version,
      status: installedStatus,
      error: null,
      installed_at: '2026-01-01T00:00:00Z',
      updated_at: '2026-01-02T00:00:00Z',
    },
  }
}

describe('features/modules/api: контракт с backend', () => {
  it('устанавливает модуль через POST /modules/{key}/install с версией', async () => {
    server.use(
      http.post(`${API}/workspaces/w1/modules/booking/install`, async ({ request }) => {
        await capture(request)
        return HttpResponse.json(moduleCardDto('installed', '1.2.0'))
      }),
    )

    const module = await installWorkspaceModule('w1', 'booking', '1.2.0')

    expect(calls).toEqual([
      {
        method: 'POST',
        path: '/workspaces/w1/modules/booking/install',
        body: { version: '1.2.0' },
      },
    ])
    expect(module.key).toBe('booking')
    expect(module.installed?.version).toBe('1.2.0')
    expect(module.installed?.status).toBe('installed')
    expect(module.coreApi).toBe(1)
    expect(module.frontend).toBe('booking')
  })

  it('устанавливает модуль без версии пустым телом', async () => {
    server.use(
      http.post(`${API}/workspaces/w1/modules/booking/install`, async ({ request }) => {
        await capture(request)
        return HttpResponse.json(moduleCardDto('installed', '1.2.0'))
      }),
    )

    await installWorkspaceModule('w1', 'booking')

    expect(calls).toEqual([
      { method: 'POST', path: '/workspaces/w1/modules/booking/install', body: {} },
    ])
  })

  it('удаляет модуль с проекта через DELETE /modules/{key}', async () => {
    server.use(
      http.delete(`${API}/workspaces/w1/modules/booking`, async ({ request }) => {
        await capture(request)
        return HttpResponse.json(moduleCardDto('uninstalled', '1.2.0'))
      }),
    )

    const module = await uninstallWorkspaceModule('w1', 'booking')

    expect(calls).toEqual([{ method: 'DELETE', path: '/workspaces/w1/modules/booking', body: null }])
    expect(module.installed?.status).toBe('uninstalled')
  })

  it('читает каталог через GET /modules', async () => {
    server.use(
      http.get(`${API}/workspaces/w1/modules`, async ({ request }) => {
        await capture(request)
        return HttpResponse.json([moduleCardDto('installed', '1.1.0')])
      }),
    )

    const modules = await listWorkspaceModules('w1')

    expect(calls).toEqual([{ method: 'GET', path: '/workspaces/w1/modules', body: null }])
    expect(modules).toHaveLength(1)
    expect(modules[0].availableVersion).toBe('1.2.0')
    expect(modules[0].installed?.version).toBe('1.1.0')
  })

  it('читает модули ассистента через GET /assistants/{id}/modules', async () => {
    server.use(
      http.get(`${API}/workspaces/w1/assistants/a1/modules`, async ({ request }) => {
        await capture(request)
        return HttpResponse.json([
          {
            key: 'booking',
            name: 'Записи',
            enabled: true,
            settings: { timezone: 'Europe/Moscow' },
            frontend: 'booking',
            scenario_nodes: ['booking_slot'],
          },
        ])
      }),
    )

    const modules = await listAssistantModules('w1', 'a1')

    expect(calls).toEqual([
      { method: 'GET', path: '/workspaces/w1/assistants/a1/modules', body: null },
    ])
    expect(modules[0].enabled).toBe(true)
    expect(modules[0].settings).toEqual({ timezone: 'Europe/Moscow' })
  })

  it('переключает модуль ассистента через PUT /assistants/{id}/modules/{key}', async () => {
    server.use(
      http.put(`${API}/workspaces/w1/assistants/a1/modules/booking`, async ({ request }) => {
        await capture(request)
        return HttpResponse.json({
          key: 'booking',
          name: 'Записи',
          enabled: true,
          settings: { timezone: 'Europe/Moscow' },
          frontend: 'booking',
          scenario_nodes: ['booking_slot'],
        })
      }),
    )

    const module = await updateAssistantModule('w1', 'a1', 'booking', { enabled: true })

    expect(calls).toEqual([
      {
        method: 'PUT',
        path: '/workspaces/w1/assistants/a1/modules/booking',
        body: { enabled: true },
      },
    ])
    expect(module.enabled).toBe(true)
    expect(module.settings).toEqual({ timezone: 'Europe/Moscow' })
  })
})
