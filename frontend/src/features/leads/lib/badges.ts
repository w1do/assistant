import type { LeadDeliveryStatus, LeadStatus } from '@/entities/lead'

export function leadStatusBadgeClass(status: LeadStatus): string {
  if (status === 'confirmed') {
    return 'border-success/35 bg-success/12 text-success'
  }
  if (status === 'declined') {
    return 'border-destructive/35 bg-destructive/12 text-destructive'
  }
  return 'border-white/12 bg-white/[0.04] text-muted-foreground'
}

export function leadDeliveryBadgeClass(status: LeadDeliveryStatus): string {
  if (status === 'delivered') {
    return 'border-success/35 bg-success/12 text-success'
  }
  if (status === 'partial') {
    return 'border-warning/35 bg-warning/12 text-warning'
  }
  if (status === 'failed') {
    return 'border-destructive/35 bg-destructive/12 text-destructive'
  }
  if (status === 'no_admins') {
    return 'border-warning/35 bg-warning/12 text-warning'
  }
  return 'border-white/12 bg-white/[0.04] text-muted-foreground'
}
