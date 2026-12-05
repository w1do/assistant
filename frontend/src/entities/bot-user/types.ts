export interface BotUser {
  id: string
  telegramUserId: number
  username: string | null
  firstName: string | null
  lastName: string | null
  languageCode: string | null
  tags: string[]
  tagsManual: string[]
  isBlocked: boolean
  firstSeenAt: string
  lastMessageAt: string | null
  messagesCount: number
}

export interface BotUserPage {
  items: BotUser[]
  total: number
}

export interface BotUserTag {
  tag: string
  count: number
}

export type BotMessageRole = 'user' | 'assistant' | 'system'

export interface BotMessageSource {
  filename: string
  page: number | null
  score: number | null
}

export interface BotUserMessage {
  id: string
  role: BotMessageRole
  content: string
  sources: BotMessageSource[]
  isFallback: boolean
  isEscalation: boolean
  createdAt: string
}

export function getBotUserDisplayName(user: Pick<BotUser, 'firstName' | 'lastName' | 'username' | 'telegramUserId'>): string {
  const fullName = [user.firstName, user.lastName].filter(Boolean).join(' ').trim()
  return fullName || (user.username ? `@${user.username}` : `ID ${user.telegramUserId}`)
}

export function getBotUserInitials(
  user: Pick<BotUser, 'firstName' | 'lastName' | 'username'>,
): string {
  const parts = [user.firstName, user.lastName].filter(Boolean) as string[]
  if (parts.length > 0) {
    return parts
      .slice(0, 2)
      .map((part) => part[0]?.toUpperCase() ?? '')
      .join('')
  }
  return user.username?.[0]?.toUpperCase() ?? '?'
}
