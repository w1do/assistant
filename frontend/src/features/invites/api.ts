import { mapInviteAccept, mapInvitePreview } from '@/entities/invite'
import type { InviteAcceptResult, InvitePreview } from '@/entities/invite'
import type { InviteAcceptDto, InvitePreviewDto } from '@/entities/invite/mappers'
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
