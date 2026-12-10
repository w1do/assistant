import { GUARD_EVENT_SNIPPET_LIMIT } from '../schemas'

/** Фрагмент срабатывания показываем одной строкой: длинный текст обрезаем. */
export function truncateGuardSnippet(
  value: string,
  limit: number = GUARD_EVENT_SNIPPET_LIMIT,
): string {
  const normalized = value.replace(/\s+/g, ' ').trim()
  if (normalized.length <= limit) {
    return normalized
  }

  return `${normalized.slice(0, limit - 1).trimEnd()}…`
}
