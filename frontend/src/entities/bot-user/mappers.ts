import type {
  BotMessageRole,
  BotMessageSource,
  BotUser,
  BotUserMessage,
  BotUserPage,
  BotUserTag,
} from './types'

export interface BotUserDto {
  id: string
  telegram_user_id: number
  username: string | null
  first_name: string | null
  last_name: string | null
  language_code: string | null
  tags: string[]
  tags_manual: string[]
  is_blocked: boolean
  first_seen_at: string
  last_message_at: string | null
  messages_count: number
}

export interface BotUserListDto {
  items: BotUserDto[]
  total: number
}

export interface BotUserTagDto {
  tag: string
  count: number
}

export interface BotMessageSourceDto {
  filename?: string
  page?: number | null
  score?: number | null
}

export interface BotUserMessageDto {
  id: string
  role: string
  content: string
  sources?: BotMessageSourceDto[]
  is_fallback: boolean
  is_escalation: boolean
  created_at: string
}

const ROLES: readonly BotMessageRole[] = ['user', 'assistant', 'system']

export function mapBotUser(dto: BotUserDto): BotUser {
  return {
    id: dto.id,
    telegramUserId: dto.telegram_user_id,
    username: dto.username,
    firstName: dto.first_name,
    lastName: dto.last_name,
    languageCode: dto.language_code,
    tags: dto.tags ?? [],
    tagsManual: dto.tags_manual ?? [],
    isBlocked: Boolean(dto.is_blocked),
    firstSeenAt: dto.first_seen_at,
    lastMessageAt: dto.last_message_at,
    messagesCount: dto.messages_count ?? 0,
  }
}

export function mapBotUserPage(dto: BotUserListDto): BotUserPage {
  return {
    items: (dto.items ?? []).map(mapBotUser),
    total: dto.total ?? 0,
  }
}

export function mapBotUserTag(dto: BotUserTagDto): BotUserTag {
  return { tag: dto.tag, count: dto.count }
}

function mapMessageRole(value: string): BotMessageRole {
  return ROLES.includes(value as BotMessageRole) ? (value as BotMessageRole) : 'system'
}

function mapSource(dto: BotMessageSourceDto): BotMessageSource | null {
  if (!dto.filename) {
    return null
  }
  return {
    filename: dto.filename,
    page: dto.page ?? null,
    score: dto.score ?? null,
  }
}

export function mapBotUserMessage(dto: BotUserMessageDto): BotUserMessage {
  return {
    id: dto.id,
    role: mapMessageRole(dto.role),
    content: dto.content,
    sources: (dto.sources ?? [])
      .map(mapSource)
      .filter((source): source is BotMessageSource => source !== null),
    isFallback: Boolean(dto.is_fallback),
    isEscalation: Boolean(dto.is_escalation),
    createdAt: dto.created_at,
  }
}
