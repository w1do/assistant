import { act, renderHook } from '@testing-library/react'
import { beforeEach, describe, expect, it } from 'vitest'

import { useSidebarCollapsed } from './use-sidebar-collapsed'

const STORAGE_KEY = 'assistant-platform:sidebar-collapsed'

describe('useSidebarCollapsed', () => {
  beforeEach(() => {
    window.localStorage.clear()
  })

  it('по умолчанию панель развёрнута и сворачивается по переключателю', () => {
    const { result } = renderHook(() => useSidebarCollapsed())

    expect(result.current.collapsed).toBe(false)

    act(() => result.current.toggle())

    expect(result.current.collapsed).toBe(true)
    expect(window.localStorage.getItem(STORAGE_KEY)).toBe('true')
  })

  it('восстанавливает свёрнутое состояние из localStorage', () => {
    window.localStorage.setItem(STORAGE_KEY, 'true')

    const { result } = renderHook(() => useSidebarCollapsed())

    expect(result.current.collapsed).toBe(true)
  })
})
