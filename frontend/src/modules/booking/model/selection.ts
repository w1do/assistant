const STORAGE_PREFIX = 'assistant-platform:booking-assistant:'

function storageKey(workspaceId: string): string {
  return `${STORAGE_PREFIX}${workspaceId}`
}

/** Запомненный ассистент календаря «Записей» для проекта. */
export function readStoredAssistantId(workspaceId: string): string | null {
  try {
    return window.localStorage.getItem(storageKey(workspaceId))
  } catch {
    return null
  }
}

/** Запоминает выбранного ассистента: при следующем заходе календарь откроется на нём. */
export function storeAssistantId(workspaceId: string, assistantId: string): void {
  try {
    window.localStorage.setItem(storageKey(workspaceId), assistantId)
  } catch {
    // Приватный режим браузера: выбор живёт до перезагрузки страницы.
  }
}

/**
 * Ассистент для календаря: первый доступный из подсказок (адрес, память браузера),
 * иначе первый из списка. `null` — ассистентов с включённым модулем нет.
 */
export function pickAssistantId(
  available: readonly string[],
  preferred: readonly (string | null | undefined)[],
): string | null {
  for (const candidate of preferred) {
    if (candidate && available.includes(candidate)) {
      return candidate
    }
  }

  return available[0] ?? null
}
