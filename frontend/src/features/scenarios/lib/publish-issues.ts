import type { ValidationIssue } from '@/entities/scenario'
import { isApiError } from '@/shared/api/errors'

function toValidationIssue(item: unknown): ValidationIssue | null {
  if (typeof item !== 'object' || item === null) {
    return null
  }

  const record = item as Record<string, unknown>
  if (typeof record.code !== 'string' || typeof record.message !== 'string') {
    return null
  }

  return {
    code: record.code,
    message: record.message,
    nodeId: typeof record.node_id === 'string' ? record.node_id : null,
    edgeId: typeof record.edge_id === 'string' ? record.edge_id : null,
  }
}

/** Ошибки валидатора приходят в details ответа 409 scenario_invalid. */
export function extractValidationIssues(error: unknown): ValidationIssue[] {
  if (!isApiError(error) || !Array.isArray(error.details)) {
    return []
  }

  return error.details.flatMap((item) => {
    const issue = toValidationIssue(item)
    return issue ? [issue] : []
  })
}

export function summarizeIssues(issues: ValidationIssue[], limit = 3): string {
  const messages = issues.slice(0, limit).map((issue) => issue.message)
  const rest = issues.length - messages.length
  return rest > 0 ? `${messages.join('; ')}; и ещё ${rest}` : messages.join('; ')
}
