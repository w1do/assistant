import { describe, expect, it } from 'vitest'

import {
  collectAssistantTabs,
  collectScenarioNodes,
  findModule,
  registeredModules,
  selectModules,
} from '@/modules'

describe('регистрация модуля «Записи»', () => {
  it('добавляет модуль booking во фронтенд-реестр', () => {
    const module = findModule(registeredModules, 'booking')

    expect(module).toBeDefined()
    expect(registeredModules.filter((item) => item.key === 'booking')).toHaveLength(1)
  })

  it('добавляет вкладку «Записи» в карточку ассистента', () => {
    const tabs = collectAssistantTabs(selectModules(registeredModules, ['booking']), [
      'settings',
      'modules',
    ])

    expect(tabs).toHaveLength(1)
    expect(tabs[0]).toMatchObject({ id: 'booking', label: 'Записи' })
  })

  it('добавляет ноду «Запись» с данными заявки в палитру сценариев', () => {
    const nodes = collectScenarioNodes(selectModules(registeredModules, ['booking']))

    expect(nodes).toHaveLength(1)
    expect(nodes[0]?.type).toBe('booking')
    expect(nodes[0]?.label).toBe('Запись')
    expect(nodes[0]?.palette.description).toContain('Свободные слоты')
    expect(nodes[0]?.editor).toBeDefined()
    expect(nodes[0]?.createData()).toEqual({
      title: 'Записаться',
      ask_contact: true,
      success_text: 'Заявка отправлена, ждите подтверждения',
    })
  })

  it('показывает части модуля только когда он включён у ассистента', () => {
    expect(selectModules(registeredModules, [])).toEqual([])
    expect(collectAssistantTabs(selectModules(registeredModules, []))).toEqual([])
    expect(collectScenarioNodes(selectModules(registeredModules, []))).toEqual([])
  })
})
