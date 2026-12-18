import { describe, expect, it } from 'vitest'

import { ApiError, createApiError } from './errors'
import { readError } from './http-client'

describe('trace_id в ApiError', () => {
  it('берёт trace_id из конверта ошибки', () => {
    const error = createApiError(500, {
      error: { code: 'internal_error', message: 'Внутренняя ошибка', details: null },
      trace_id: 'trace-42',
    })

    expect(error).toBeInstanceOf(ApiError)
    expect(error.traceId).toBe('trace-42')
  })

  it('берёт trace_id из заголовка X-Request-ID, если тела нет', async () => {
    const response = new Response('oops', {
      status: 502,
      headers: { 'X-Request-ID': 'trace-header' },
    })

    const error = await readError(response)

    expect(error.traceId).toBe('trace-header')
  })
})
