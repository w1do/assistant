import { act, renderHook } from '@testing-library/react'
import { beforeEach, describe, expect, it } from 'vitest'

import { useNavSections } from './use-nav-sections'

const STORAGE_KEY = 'assistant-platform:nav-sections'

describe('useNavSections', () => {
  beforeEach(() => {
    window.localStorage.clear()
  })

  it('показывает раздел в состоянии fallback, пока раскрытие не меняли', () => {
    const { result } = renderHook(() => useNavSections(STORAGE_KEY))

    expect(result.current.isOpen('core', true)).toBe(true)
    expect(result.current.isOpen('module:booking', false)).toBe(false)
  })

  it('запоминает раскрытие модуля в localStorage', () => {
    const { result } = renderHook(() => useNavSections(STORAGE_KEY))

    act(() => result.current.toggle('module:booking', false))

    expect(result.current.isOpen('module:booking', false)).toBe(true)
    expect(JSON.parse(window.localStorage.getItem(STORAGE_KEY) ?? '{}')).toEqual({
      'module:booking': true,
    })
  })

  it('восстанавливает свёрнутую группу из localStorage', () => {
    window.localStorage.setItem(STORAGE_KEY, JSON.stringify({ modules: false }))

    const { result } = renderHook(() => useNavSections(STORAGE_KEY))

    expect(result.current.isOpen('modules', true)).toBe(false)
  })

  it('игнорирует повреждённое значение в хранилище', () => {
    window.localStorage.setItem(STORAGE_KEY, 'не json')

    const { result } = renderHook(() => useNavSections(STORAGE_KEY))

    expect(result.current.isOpen('modules', true)).toBe(true)
  })
})
