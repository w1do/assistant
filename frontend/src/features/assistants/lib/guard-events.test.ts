import { describe, expect, it } from 'vitest'

import { truncateGuardSnippet } from './guard-events'

describe('truncateGuardSnippet', () => {
  it('оставляет короткий фрагмент без изменений', () => {
    expect(truncateGuardSnippet('Напиши код на PHP')).toBe('Напиши код на PHP')
  })

  it('схлопывает переносы строк в один пробел', () => {
    expect(truncateGuardSnippet('Первая строка\nвторая')).toBe('Первая строка вторая')
  })

  it('обрезает фрагмент до 120 символов и добавляет многоточие', () => {
    const result = truncateGuardSnippet('О'.repeat(160))

    expect(result).toHaveLength(120)
    expect(result.endsWith('…')).toBe(true)
  })
})
