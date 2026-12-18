import { useMutation } from '@tanstack/react-query'
import { useNavigate } from 'react-router-dom'

import { useAuth } from './auth-context'
import { confirmEmail, login, register, resendConfirmation, type LoginPayload } from './api'
import type { RegisterFormValues } from './schemas'

export interface RegisterResult {
  email: string
  requiresEmailConfirmation: boolean
}

export function useLogin() {
  const { signIn } = useAuth()

  return useMutation({
    mutationFn: (payload: LoginPayload) => login(payload),
    onSuccess: ({ accessToken, user }) => signIn(accessToken, user),
  })
}

export function useRegister() {
  const { signIn } = useAuth()

  return useMutation({
    mutationFn: async (values: RegisterFormValues): Promise<RegisterResult> => {
      const user = await register({
        email: values.email,
        password: values.password,
        fullName: values.fullName,
      })

      if (user.isEmailConfirmed) {
        const session = await login({
          email: values.email,
          password: values.password,
          rememberMe: false,
        })
        signIn(session.accessToken, session.user)
      }

      return {
        email: user.email,
        requiresEmailConfirmation: !user.isEmailConfirmed,
      }
    },
  })
}

export function useLogout() {
  const { signOut } = useAuth()
  const navigate = useNavigate()

  return useMutation({
    mutationFn: () => signOut(),
    onSettled: () => navigate('/login', { replace: true }),
  })
}

export function useConfirmEmail() {
  return useMutation({
    mutationFn: (token: string) => confirmEmail(token),
  })
}

export function useResendConfirmation() {
  return useMutation({
    mutationFn: (email: string) => resendConfirmation(email),
  })
}
