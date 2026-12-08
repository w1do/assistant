import { describe, expect, it } from 'vitest'

import { pickAssistantId } from './selection'

describe('pickAssistantId', () => {
  it('берёт ассистента из адреса страницы', () => {
    expect(pickAssistantId(['a1', 'a2'], ['a2', 'a1'])).toBe('a2')
  })

  it('берёт запомненного ассистента, если в адресе никого нет', () => {
    expect(pickAssistantId(['a1', 'a2'], [null, 'a2'])).toBe('a2')
  })

  it('открывает первого доступного, когда подсказки не подходят', () => {
    expect(pickAssistantId(['a1', 'a2'], ['a9', null])).toBe('a1')
  })

  it('возвращает null, если модуль не включён ни у одного ассистента', () => {
    expect(pickAssistantId([], ['a1'])).toBeNull()
  })
})
