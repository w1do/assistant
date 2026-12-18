import {
  clearAccessToken,
  getAccessToken,
  notifyUnauthorized,
  setAccessToken,
} from './access-token'
import { apiBaseUrl, endpoints } from './endpoints'
import { ApiError, createApiError } from './errors'
import type { RequestOptions } from './types'

const AUTH_PATHS = new Set<string>([
  endpoints.auth.login,
  endpoints.auth.register,
  endpoints.auth.refresh,
])

const NO_CONTENT = 204

let refreshPromise: Promise<string | null> | null = null

async function performRefresh(): Promise<string | null> {
  try {
    const response = await fetch(`${apiBaseUrl}${endpoints.auth.refresh}`, {
      method: 'POST',
      credentials: 'include',
      headers: { Accept: 'application/json' },
    })

    if (!response.ok) {
      clearAccessToken()
      return null
    }

    const data = (await response.json()) as { access_token?: string }
    if (!data.access_token) {
      clearAccessToken()
      return null
    }

    setAccessToken(data.access_token)
    return data.access_token
  } catch {
    return null
  }
}

export function refreshAccessToken(): Promise<string | null> {
  if (!refreshPromise) {
    refreshPromise = performRefresh().finally(() => {
      refreshPromise = null
    })
  }

  return refreshPromise
}

export async function readError(response: Response): Promise<ApiError> {
  const traceId = response.headers.get('X-Request-ID')
  try {
    const payload: unknown = await response.json()
    return createApiError(response.status, payload, traceId)
  } catch {
    return createApiError(response.status, null, traceId)
  }
}

export async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const { body, headers, auth = true, ...rest } = options
  const isAuthPath = AUTH_PATHS.has(path)

  const send = async (): Promise<Response> => {
    const requestHeaders = new Headers(headers)
    requestHeaders.set('Accept', 'application/json')
    const isFormData = body instanceof FormData

    if (body !== undefined && !isFormData) {
      requestHeaders.set('Content-Type', 'application/json')
    }

    const token = auth ? getAccessToken() : null
    if (token) {
      requestHeaders.set('Authorization', `Bearer ${token}`)
    }

    return fetch(`${apiBaseUrl}${path}`, {
      ...rest,
      headers: requestHeaders,
      credentials: 'include',
      body: body === undefined ? undefined : isFormData ? (body as FormData) : JSON.stringify(body),
    })
  }

  let response = await send()

  if (response.status === 401 && auth && !isAuthPath) {
    const token = await refreshAccessToken()
    if (token) {
      response = await send()
    }
  }

  if (response.status === 401 && !isAuthPath) {
    clearAccessToken()
    notifyUnauthorized()
  }

  if (!response.ok) {
    throw await readError(response)
  }

  if (response.status === NO_CONTENT) {
    return undefined as T
  }

  return (await response.json()) as T
}
