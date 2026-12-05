import { mapBotUserMessage, mapBotUserPage, mapBotUserTag } from '@/entities/bot-user'
import type {
  BotUser,
  BotUserMessage,
  BotUserPage,
  BotUserTag,
} from '@/entities/bot-user'
import {
  mapBotUser,
  type BotUserDto,
  type BotUserListDto,
  type BotUserMessageDto,
  type BotUserTagDto,
} from '@/entities/bot-user/mappers'
import { mapBroadcast, type BroadcastDto } from '@/entities/broadcast'
import type { Broadcast } from '@/entities/broadcast'
import { endpoints } from '@/shared/api/endpoints'
import { request } from '@/shared/api/http-client'

import { buildBotUsersQuery, type BotUsersFilters } from './lib/user-filters'

export async function listBotUsers(
  workspaceId: string,
  assistantId: string,
  filters: BotUsersFilters,
): Promise<BotUserPage> {
  const query = buildBotUsersQuery(filters)
  const data = await request<BotUserListDto>(
    `${endpoints.engagement.users(workspaceId, assistantId)}?${query}`,
  )

  return mapBotUserPage(data)
}

export async function fetchBotUser(
  workspaceId: string,
  assistantId: string,
  userId: string,
): Promise<BotUser> {
  const data = await request<BotUserDto>(
    endpoints.engagement.user(workspaceId, assistantId, userId),
  )

  return mapBotUser(data)
}

export async function listBotUserTags(
  workspaceId: string,
  assistantId: string,
): Promise<BotUserTag[]> {
  const data = await request<BotUserTagDto[]>(
    endpoints.engagement.userTags(workspaceId, assistantId),
  )

  return data.map(mapBotUserTag)
}

export async function listBotUserMessages(
  workspaceId: string,
  assistantId: string,
  userId: string,
  limit = 50,
): Promise<BotUserMessage[]> {
  const data = await request<BotUserMessageDto[]>(
    `${endpoints.engagement.userMessages(workspaceId, assistantId, userId)}?limit=${limit}`,
  )

  return data.map(mapBotUserMessage)
}

export async function updateBotUserTags(
  workspaceId: string,
  assistantId: string,
  userId: string,
  tags: string[],
): Promise<BotUser> {
  const data = await request<BotUserDto>(
    endpoints.engagement.user(workspaceId, assistantId, userId),
    { method: 'PATCH', body: { tags_manual: tags } },
  )

  return mapBotUser(data)
}

export async function listBroadcasts(
  workspaceId: string,
  assistantId: string,
): Promise<Broadcast[]> {
  const data = await request<BroadcastDto[]>(
    endpoints.engagement.broadcasts(workspaceId, assistantId),
  )

  return data.map(mapBroadcast)
}

export interface CreateBroadcastPayload {
  tag: string | null
  text: string
}

export async function createBroadcast(
  workspaceId: string,
  assistantId: string,
  payload: CreateBroadcastPayload,
): Promise<Broadcast> {
  const data = await request<BroadcastDto>(
    endpoints.engagement.broadcasts(workspaceId, assistantId),
    { method: 'POST', body: payload },
  )

  return mapBroadcast(data)
}

export async function cancelBroadcast(
  workspaceId: string,
  assistantId: string,
  broadcastId: string,
): Promise<Broadcast> {
  const data = await request<BroadcastDto>(
    endpoints.engagement.cancelBroadcast(workspaceId, assistantId, broadcastId),
    { method: 'POST' },
  )

  return mapBroadcast(data)
}
