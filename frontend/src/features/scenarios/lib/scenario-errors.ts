import { getErrorMessage, isApiError } from '@/shared/api/errors'

interface ScenarioErrorDetails {
  limit?: unknown
  reason?: unknown
}

function readDetails(details: unknown): ScenarioErrorDetails | null {
  return details && typeof details === 'object' ? (details as ScenarioErrorDetails) : null
}

function readLimit(details: ScenarioErrorDetails | null): number | null {
  return typeof details?.limit === 'number' ? details.limit : null
}

/** Текст ошибки 409/422 сценария: лимит тарифа из details и причина отказа модели. */
export function getScenarioErrorDescription(error: unknown): string {
  const message = getErrorMessage(error)
  if (!isApiError(error)) {
    return message
  }

  const details = readDetails(error.details)
  const limit = readLimit(details)

  switch (error.code) {
    case 'scenario_limit_reached':
      return limit === null
        ? message
        : `Лимит тарифа — ${limit} сценариев. Удалите лишние сценарии или смените тариф`
    case 'scenario_nodes_limit_reached':
      return limit === null
        ? message
        : `Лимит тарифа — ${limit} нод в сценарии. Уберите лишние ноды и повторите`
    case 'scenario_generation_limit_reached':
      return limit === null
        ? message
        : `Лимит тарифа — ${limit} AI-генераций в месяц. Он обновится в начале следующего месяца`
    case 'scenario_generation_failed':
      return typeof details?.reason === 'string' && details.reason
        ? `${message}. Причина: ${details.reason}`
        : message
    default:
      return message
  }
}
