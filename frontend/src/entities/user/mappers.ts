import type { CurrentUser, Membership, User } from './types'

export interface UserDto {
  id: string
  email: string
  full_name: string
  is_superadmin: boolean
  is_email_confirmed?: boolean
  email_confirmed?: boolean
}

export interface MembershipDto {
  workspace_id: string
  workspace_name: string
  role: string
}

export interface CurrentUserDto extends UserDto {
  memberships: MembershipDto[]
}

const WORKSPACE_ROLES = ['owner', 'admin', 'editor'] as const

function mapRole(role: string): Membership['role'] {
  return (WORKSPACE_ROLES as readonly string[]).includes(role)
    ? (role as Membership['role'])
    : 'editor'
}

export function mapUser(dto: UserDto): User {
  return {
    id: dto.id,
    email: dto.email,
    fullName: dto.full_name,
    isSuperadmin: dto.is_superadmin,
    isEmailConfirmed:
      typeof dto.is_email_confirmed === 'boolean'
        ? dto.is_email_confirmed
        : typeof dto.email_confirmed === 'boolean'
          ? dto.email_confirmed
          : undefined,
  }
}

export function mapMembership(dto: MembershipDto): Membership {
  return {
    workspaceId: dto.workspace_id,
    workspaceName: dto.workspace_name,
    role: mapRole(dto.role),
  }
}

export function mapCurrentUser(dto: CurrentUserDto): CurrentUser {
  return {
    ...mapUser(dto),
    memberships: (dto.memberships ?? []).map(mapMembership),
  }
}

export function withMemberships(user: User, memberships: Membership[] = []): CurrentUser {
  return { ...user, memberships }
}
