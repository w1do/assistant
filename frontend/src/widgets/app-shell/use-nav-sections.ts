import { useCallback, useEffect, useState } from 'react'

function readStoredSections(storageKey: string): Record<string, boolean> {
  try {
    const raw = window.localStorage.getItem(storageKey)
    if (!raw) {
      return {}
    }

    const parsed: unknown = JSON.parse(raw)
    if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) {
      return {}
    }

    return Object.fromEntries(
      Object.entries(parsed as Record<string, unknown>).flatMap(([key, value]) =>
        typeof value === 'boolean' ? [[key, value] as const] : [],
      ),
    )
  } catch {
    return {}
  }
}

/**
 * Раскрытие разделов боковой панели — групп и модулей. Состояние переживает переходы
 * между страницами и перезагрузку; раздел без сохранённой записи показывает `fallback`.
 */
export function useNavSections(storageKey: string) {
  const [sections, setSections] = useState<Record<string, boolean>>(() =>
    readStoredSections(storageKey),
  )

  useEffect(() => {
    try {
      window.localStorage.setItem(storageKey, JSON.stringify(sections))
    } catch {
      // Приватный режим браузера: раскрытие живёт только в текущей сессии.
    }
  }, [sections, storageKey])

  const isOpen = useCallback(
    (id: string, fallback: boolean) => sections[id] ?? fallback,
    [sections],
  )

  const toggle = useCallback((id: string, fallback: boolean) => {
    setSections((current) => ({ ...current, [id]: !(current[id] ?? fallback) }))
  }, [])

  return { isOpen, toggle }
}
