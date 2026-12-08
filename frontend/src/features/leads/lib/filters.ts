import type { LeadDeliveryStatus, LeadStatus } from '@/entities/lead'

export interface LeadsFilters {
  status: LeadStatus | null
  deliveryStatus: LeadDeliveryStatus | null
  page: number
  pageSize: number
}

export const DEFAULT_LEADS_PAGE_SIZE = 25

export function buildLeadsQuery(filters: LeadsFilters): string {
  const params = new URLSearchParams()

  if (filters.status) {
    params.set('status', filters.status)
  }
  if (filters.deliveryStatus) {
    params.set('delivery_status', filters.deliveryStatus)
  }

  params.set('page', String(filters.page))
  params.set('page_size', String(filters.pageSize))

  return params.toString()
}
