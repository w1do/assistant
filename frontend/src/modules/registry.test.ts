import type { NodeProps } from '@xyflow/react'
import { lazy, type ComponentType } from 'react'
import { describe, expect, it } from 'vitest'

import {
  collectAssistantTabs,
  collectModuleNavigation,
  collectScenarioNodes,
  findModule,
  selectModules,
  workspacePageHref,
  type FrontendModule,
  type ModuleAssistantTabProps,
  type ModuleWorkspacePage,
  type ModuleScenarioNode,
} from './registry'

const AssistantTabStub: ComponentType<ModuleAssistantTabProps> = () => null
const WorkspacePageStub: ComponentType = () => null
const ScenarioNodeStub: ComponentType<NodeProps> = () => null

const SCHEDULE_TAB = lazy(async () => ({ default: AssistantTabStub }))
const CRM_TAB = lazy(async () => ({ default: AssistantTabStub }))
const SETTINGS_TAB = lazy(async () => ({ default: AssistantTabStub }))
const CALENDAR_TAB = lazy(async () => ({ default: WorkspacePageStub }))

const CALENDAR_PAGE: ModuleWorkspacePage = {
  id: 'calendar',
  label: 'Календарь',
  path: '/workspaces/:workspaceId/m/booking/calendar',
  component: CALENDAR_TAB,
}

function scenarioNode(type: string, label = type): ModuleScenarioNode {
  return {
    type,
    label,
    component: ScenarioNodeStub,
    createData: () => ({}),
    palette: { description: 'Нода модуля' },
  }
}

const BOOKING: FrontendModule = {
  key: 'booking',
  assistantTabs: [{ id: 'booking-schedule', label: 'Расписание', component: SCHEDULE_TAB }],
  workspacePages: [CALENDAR_PAGE],
  scenarioNodes: [scenarioNode('booking_slot', 'Запись на слот')],
}

const CRM: FrontendModule = {
  key: 'crm',
  assistantTabs: [
    { id: 'crm-deals', label: 'Сделки', component: CRM_TAB },
    { id: 'settings', label: 'Настройки CRM', component: SETTINGS_TAB },
  ],
  scenarioNodes: [scenarioNode('message', 'Подмена ноды ядра'), scenarioNode('crm_deal')],
}

const MODULES = [BOOKING, CRM] as const

describe('реестр фронтенд-модулей', () => {
  it('выбирает только модули из списка включённых, сохраняя порядок регистрации', () => {
    expect(selectModules(MODULES, ['crm'])).toEqual([CRM])
    expect(selectModules(MODULES, ['crm', 'booking'])).toEqual([BOOKING, CRM])
    expect(selectModules(MODULES, [])).toEqual([])
  })

  it('сливает вкладки включённых модулей и пропускает занятые вкладки ядра', () => {
    const tabs = collectAssistantTabs(selectModules(MODULES, ['booking', 'crm']), ['settings'])

    expect(tabs.map((tab) => tab.id)).toEqual(['booking-schedule', 'crm-deals'])
    expect(tabs.map((tab) => tab.label)).toEqual(['Расписание', 'Сделки'])
  })

  it('добавляет ноды модулей и не переопределяет типы нод ядра', () => {
    const nodes = collectScenarioNodes(selectModules(MODULES, ['booking', 'crm']))

    expect(nodes.map((node) => node.type)).toEqual(['booking_slot', 'crm_deal'])
  })

  it('находит модуль по ключу из API', () => {
    expect(findModule(MODULES, 'booking')).toBe(BOOKING)
    expect(findModule(MODULES, 'unknown')).toBeUndefined()
  })

  it('собирает страницы проекта только для установленных модулей', () => {
    expect(collectModuleNavigation(MODULES, ['booking', 'crm'])).toEqual([
      { module: BOOKING, pages: [CALENDAR_PAGE] },
    ])
    expect(collectModuleNavigation(MODULES, ['crm'])).toEqual([])
  })

  it('подставляет проект в адрес страницы модуля', () => {
    expect(workspacePageHref(CALENDAR_PAGE, 'w1')).toBe('/workspaces/w1/m/booking/calendar')
  })
})
