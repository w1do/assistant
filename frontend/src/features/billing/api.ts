import {
  mapBillingTransaction,
  mapWorkspaceBilling,
  type BillingTransactionDto,
  type WorkspaceBillingDto,
} from '@/entities/billing'
import type { BillingTransaction, WorkspaceBilling } from '@/entities/billing'
import { endpoints } from '@/shared/api/endpoints'
import { request } from '@/shared/api/http-client'

export async function fetchWorkspaceBilling(workspaceId: string): Promise<WorkspaceBilling> {
  const data = await request<WorkspaceBillingDto>(endpoints.billing.byWorkspace(workspaceId))
  return mapWorkspaceBilling(data)
}

export async function listBillingTransactions(
  workspaceId: string,
  page: number,
  pageSize: number,
): Promise<BillingTransaction[]> {
  const query = new URLSearchParams({ page: String(page), page_size: String(pageSize) })
  const data = await request<BillingTransactionDto[]>(
    `${endpoints.billing.transactions(workspaceId)}?${query.toString()}`,
  )

  return data.map(mapBillingTransaction)
}

export async function activatePromoCode(
  workspaceId: string,
  code: string,
): Promise<WorkspaceBilling> {
  const data = await request<WorkspaceBillingDto>(endpoints.billing.promoCode(workspaceId), {
    method: 'POST',
    body: { code },
  })

  return mapWorkspaceBilling(data)
}
