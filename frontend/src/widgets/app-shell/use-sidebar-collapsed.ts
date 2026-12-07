import { useCallback, useEffect, useState } from 'react'

const STORAGE_KEY = 'assistant-platform:sidebar-collapsed'

function readStoredCollapsed(): boolean {
  try {
    return window.localStorage.getItem(STORAGE_KEY) === 'true'
  } catch {
    return false
  }
}

/**
 * Свёрнутость боковой панели: состояние переживает переходы между страницами
 * и перезагрузку. На экранах уже lg панель всегда живёт в мобильном drawer.
 */
export function useSidebarCollapsed() {
  const [collapsed, setCollapsed] = useState(readStoredCollapsed)

  useEffect(() => {
    try {
      window.localStorage.setItem(STORAGE_KEY, String(collapsed))
    } catch {
      // Приватный режим браузера: состояние остаётся только на текущую сессию.
    }
  }, [collapsed])

  const toggle = useCallback(() => setCollapsed((current) => !current), [])

  return { collapsed, toggle }
}
