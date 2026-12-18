import {
  mapInviteAccept,
  mapInvitePreview,
  type InviteAcceptDto,
  type InviteAcceptResult,
  type InvitePreview,
  type InvitePreviewDto,
} from '@/entities/invite'
import { endpoints } from '@/shared/api/endpoints'
import { request } from '@/shared/api/http-client'

export async function fetchInvite(token: string): Promise<InvitePreview> {
  const data = await request<InvitePreviewDto>(endpoints.invites.byToken(token), {
    auth: false,
  })

  return mapInvitePreview(data)
}

export async function acceptInvite(token: string): Promise<InviteAcceptResult> {
  const data = await request<InviteAcceptDto>(endpoints.invites.accept(token), {
    method: 'POST',
  })

  return mapInviteAccept(data)
}
