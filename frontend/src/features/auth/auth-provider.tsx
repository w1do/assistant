import { useQueryClient } from '@tanstack/react-query'
import { useCallback, useEffect, useMemo, useState, type ReactNode } from 'react'

import type { CurrentUser } from '@/entities/user'
import { clearAccessToken, onUnauthorized, setAccessToken } from '@/shared/api/access-token'

import { fetchMe, logout as logoutRequest, restoreSession } from './api'
import { AuthContext, type AuthStatus } from './auth-context'

export function AuthProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient()
  const [user, setUser] = useState<CurrentUser | null>(null)
  const [status, setStatus] = useState<AuthStatus>('loading')

  useEffect(() => {
    let active = true

    restoreSession()
      .then((nextUser) => {
        if (!active) return
        setUser(nextUser)
        setStatus('authenticated')
      })
      .catch(() => {
        if (!active) return
        clearAccessToken()
        setUser(null)
        setStatus('unauthenticated')
      })

    return () => {
      active = false
    }
  }, [])

  useEffect(
    () =>
      onUnauthorized(() => {
        setUser(null)
        setStatus('unauthenticated')
      }),
    [],
  )

  const signIn = useCallback(
    (accessToken: string, nextUser: CurrentUser) => {
      queryClient.clear()
      setAccessToken(accessToken)
      setUser(nextUser)
      setStatus('authenticated')
    },
    [queryClient],
  )

  const signOut = useCallback(async () => {
    try {
      await logoutRequest()
    } catch {
      // Сессия на сервере могла уже истечь — локальное состояние сбрасываем в любом случае.
    } finally {
      clearAccessToken()
      queryClient.clear()
      setUser(null)
      setStatus('unauthenticated')
    }
  }, [queryClient])

  const refreshUser = useCallback(async () => {
    try {
      const nextUser = await fetchMe()
      setUser(nextUser)
      setStatus('authenticated')
      return nextUser
    } catch {
      return null
    }
  }, [])

  const value = useMemo(
    () => ({
      user,
      status,
      isAuthenticated: status === 'authenticated',
      signIn,
      signOut,
      refreshUser,
    }),
    [user, status, signIn, signOut, refreshUser],
  )

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}
