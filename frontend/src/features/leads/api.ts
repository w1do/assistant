import { mapLead, type Lead, type LeadDto, type LeadStatus } from '@/entities/lead'
import { endpoints } from '@/shared/api/endpoints'
import { request } from '@/shared/api/http-client'

import { buildLeadsQuery, type LeadsFilters } from './lib/filters'

export async function listLeads(
  workspaceId: string,
  assistantId: string,
  filters: LeadsFilters,
): Promise<Lead[]> {
  const query = buildLeadsQuery(filters)
  const data = await request<LeadDto[]>(
    `${endpoints.leads.list(workspaceId, assistantId)}?${query}`,
  )

  return data.map(mapLead)
}

export async function resendLead(
  workspaceId: string,
  assistantId: string,
  leadId: string,
): Promise<Lead> {
  const data = await request<LeadDto>(endpoints.leads.resend(workspaceId, assistantId, leadId), {
    method: 'POST',
  })

  return mapLead(data)
}

export async function updateLeadStatus(
  workspaceId: string,
  assistantId: string,
  leadId: string,
  status: LeadStatus,
): Promise<Lead> {
  const data = await request<LeadDto>(endpoints.leads.byId(workspaceId, assistantId, leadId), {
    method: 'PATCH',
    body: { status },
  })

  return mapLead(data)
}
