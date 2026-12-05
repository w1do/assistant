import { useMutation } from '@tanstack/react-query'
import { useNavigate } from 'react-router-dom'

import { useAuth } from './auth-context'
import { confirmEmail, login, register, resendConfirmation, type LoginPayload } from './api'
import type { RegisterFormValues } from './schemas'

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
    mutationFn: async (values: RegisterFormValues) => {
      await register({
        email: values.email,
        password: values.password,
        fullName: values.fullName,
      })

      return login({
        email: values.email,
        password: values.password,
        rememberMe: false,
      })
    },
    onSuccess: ({ accessToken, user }) => signIn(accessToken, user),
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
    mutationFn: () => resendConfirmation(),
  })
}
