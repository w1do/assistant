let accessToken: string | null = null

const unauthorizedListeners = new Set<() => void>()

export function getAccessToken(): string | null {
  return accessToken
}

export function setAccessToken(token: string | null) {
  accessToken = token
}

export function clearAccessToken() {
  accessToken = null
}

export function onUnauthorized(listener: () => void): () => void {
  unauthorizedListeners.add(listener)

  return () => {
    unauthorizedListeners.delete(listener)
  }
}

export function notifyUnauthorized() {
  for (const listener of unauthorizedListeners) {
    listener()
  }
}
