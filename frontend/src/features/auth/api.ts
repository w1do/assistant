import { mapCurrentUser, mapUser, withMemberships } from '@/entities/user'
import type { CurrentUser, CurrentUserDto, User, UserDto } from '@/entities/user'
import { endpoints } from '@/shared/api/endpoints'
import { ApiError } from '@/shared/api/errors'
import { refreshAccessToken, request } from '@/shared/api/http-client'

export interface AuthSession {
  accessToken: string
  user: CurrentUser
}

interface AuthResponseDto {
  access_token: string
  token_type: string
  expires_in: number
  user: UserDto
}

export interface LoginPayload {
  email: string
  password: string
  rememberMe: boolean
}

export interface RegisterPayload {
  email: string
  password: string
  fullName: string
}

export async function login(payload: LoginPayload): Promise<AuthSession> {
  const data = await request<AuthResponseDto>(endpoints.auth.login, {
    method: 'POST',
    auth: false,
    body: {
      email: payload.email,
      password: payload.password,
      remember_me: payload.rememberMe,
    },
  })

  return {
    accessToken: data.access_token,
    user: withMemberships(mapUser(data.user)),
  }
}

export async function register(payload: RegisterPayload): Promise<User> {
  const data = await request<UserDto>(endpoints.auth.register, {
    method: 'POST',
    auth: false,
    body: {
      email: payload.email,
      password: payload.password,
      full_name: payload.fullName,
    },
  })

  return mapUser(data)
}

export async function fetchMe(): Promise<CurrentUser> {
  const data = await request<CurrentUserDto>(endpoints.auth.me)
  return mapCurrentUser(data)
}

export async function restoreSession(): Promise<CurrentUser> {
  const accessToken = await refreshAccessToken()

  if (!accessToken) {
    throw new ApiError(401, 'unauthorized', 'Сессия истекла')
  }

  return fetchMe()
}

export async function logout(): Promise<void> {
  await request<void>(endpoints.auth.logout, { method: 'POST' })
}

export async function confirmEmail(token: string): Promise<void> {
  await request<void>(endpoints.auth.confirmEmail, {
    method: 'POST',
    auth: false,
    body: { token },
  })
}

export async function resendConfirmation(email: string): Promise<void> {
  await request<void>(endpoints.auth.resendConfirmation, {
    method: 'POST',
    auth: false,
    body: { email },
  })
}
