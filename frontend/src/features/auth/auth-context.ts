import { createContext, useContext } from 'react'

import type { CurrentUser } from '@/entities/user'

export type AuthStatus = 'loading' | 'authenticated' | 'unauthenticated'

export interface AuthContextValue {
  user: CurrentUser | null
  status: AuthStatus
  isAuthenticated: boolean
  signIn: (accessToken: string, user: CurrentUser) => void
  signOut: () => Promise<void>
  refreshUser: () => Promise<CurrentUser | null>
}

export const AuthContext = createContext<AuthContextValue | null>(null)

export function useAuth(): AuthContextValue {
  const context = useContext(AuthContext)

  if (!context) {
    throw new Error('useAuth должен использоваться внутри AuthProvider')
  }

  return context
}
