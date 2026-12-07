import {
  Loader2,
  Pencil,
  Plus,
  RefreshCw,
  Ticket,
  Trash2,
  TriangleAlert,
} from 'lucide-react'
import { useState } from 'react'
import { toast } from 'sonner'

import { promoCodeKindLabels } from '@/entities/billing'
import type { PromoCode } from '@/entities/billing'
import { getErrorMessage } from '@/shared/api/errors'
import { cn } from '@/shared/lib/cn'
import { formatDate } from '@/shared/lib/format'
import { Badge } from '@/shared/ui/badge'
import { Button } from '@/shared/ui/button'
import { ConfirmDialog } from '@/shared/ui/confirm-dialog'
import { EmptyState } from '@/shared/ui/empty-state'
import { Skeleton } from '@/shared/ui/skeleton'
import { Switch } from '@/shared/ui/switch'

import { useDeletePromoCode, usePromoCodes, useUpdatePromoCode } from '../hooks'
import { PromoCodeDialog } from './promo-code-dialog'

export function PromoCodesPanel() {
  const promoCodesQuery = usePromoCodes()
  const updatePromo = useUpdatePromoCode()
  const deletePromo = useDeletePromoCode()
  const [now] = useState(() => Date.now())

  const [dialogOpen, setDialogOpen] = useState(false)
  const [editing, setEditing] = useState<PromoCode | null>(null)
  const [deleteTarget, setDeleteTarget] = useState<PromoCode | null>(null)

  const promoCodes = promoCodesQuery.data ?? []

  const openCreate = () => {
    setEditing(null)
    setDialogOpen(true)
  }

  const openEdit = (promo: PromoCode) => {
    setEditing(promo)
    setDialogOpen(true)
  }

  const toggleActive = async (promo: PromoCode, isActive: boolean) => {
    try {
      await updatePromo.mutateAsync({
        promoId: promo.id,
        payload: {
          code: promo.code,
          kind: promo.kind,
          percent: promo.percent,
          discountDays: promo.discountDays,
          expiresAt: promo.expiresAt,
          maxRedemptions: promo.maxRedemptions,
          isActive,
        },
      })
      toast.success(isActive ? 'Промокод включён' : 'Промокод отключён', {
        description: promo.code,
      })
    } catch (error) {
      toast.error('Не удалось изменить промокод', { description: getErrorMessage(error) })
    }
  }

  const handleDelete = async () => {
    if (!deleteTarget) return

    try {
      await deletePromo.mutateAsync(deleteTarget.id)
      toast.success('Промокод удалён', { description: deleteTarget.code })
      setDeleteTarget(null)
    } catch (error) {
      toast.error('Не удалось удалить промокод', { description: getErrorMessage(error) })
    }
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-sm text-muted-foreground">
          {promoCodes.length > 0
            ? `${promoCodes.length} кодов: бонусы к пополнению и скидки на запросы`
            : 'Промокодов пока нет'}
        </p>
        <Button type="button" onClick={openCreate}>
          <Plus />
          Новый промокод
        </Button>
      </div>

      <div className="overflow-hidden rounded-2xl border border-white/8">
        {promoCodesQuery.isPending ? (
          <div className="space-y-2 p-3" aria-busy="true">
            {Array.from({ length: 3 }).map((_, index) => (
              <div key={index} className="flex items-center gap-3 px-1 py-2">
                <Skeleton className="h-3.5 w-28" />
                <Skeleton className="h-3.5 flex-1" />
                <Skeleton className="h-5 w-10 rounded-full" />
              </div>
            ))}
          </div>
        ) : promoCodesQuery.isError ? (
          <div className="p-3">
            <EmptyState
              compact
              icon={TriangleAlert}
              title="Не удалось загрузить промокоды"
              description={getErrorMessage(promoCodesQuery.error)}
              action={
                <Button
                  size="sm"
                  variant="outline"
                  onClick={() => void promoCodesQuery.refetch()}
                  disabled={promoCodesQuery.isFetching}
                >
                  <RefreshCw className={promoCodesQuery.isFetching ? 'animate-spin' : undefined} />
                  Повторить
                </Button>
              }
            />
          </div>
        ) : promoCodes.length === 0 ? (
          <div className="p-3">
            <EmptyState
              compact
              icon={Ticket}
              title="Промокодов нет"
              description="Создайте бонус к пополнению или скидку на стоимость запроса."
            />
          </div>
        ) : (
          promoCodes.map((promo) => {
            const toggling = updatePromo.isPending && updatePromo.variables?.promoId === promo.id
            const deleting = deletePromo.isPending && deletePromo.variables === promo.id
            const expired = promo.expiresAt
              ? new Date(promo.expiresAt).getTime() < now
              : false

            return (
              <div
                key={promo.id}
                className="grid w-full grid-cols-1 gap-2 border-b border-white/[0.06] px-3 py-3 last:border-0 hover:bg-white/[0.03] md:grid-cols-[140px_170px_80px_120px_190px_auto] md:items-center md:gap-3"
              >
                <div className="min-w-0">
                  <p className="truncate font-mono text-sm text-foreground">{promo.code}</p>
                  <p className="text-[11px] text-muted-foreground">
                    создан {formatDate(promo.createdAt)}
                  </p>
                </div>

                <Badge
                  variant="outline"
                  className={cn(
                    'w-fit rounded-full px-2 py-0.5 text-[11px]',
                    promo.kind === 'bonus'
                      ? 'border-primary/30 bg-primary/12 text-foreground'
                      : 'border-white/12 bg-white/[0.04] text-muted-foreground',
                  )}
                >
                  {promoCodeKindLabels[promo.kind]}
                </Badge>

                <span className="text-sm text-foreground">{promo.percent}%</span>

                <span className="text-xs text-muted-foreground">
                  {promo.kind === 'discount'
                    ? promo.discountDays
                      ? `${promo.discountDays} дн.`
                      : 'бессрочно'
                    : 'к пополнению'}
                </span>

                <div className="min-w-0 text-xs text-muted-foreground">
                  <p className="flex flex-wrap items-center gap-1.5">
                    {promo.expiresAt ? `до ${formatDate(promo.expiresAt)}` : 'без срока'}
                    {expired ? (
                      <Badge
                        variant="outline"
                        className="rounded-full border-destructive/35 bg-destructive/12 px-1.5 py-0 text-[10px] text-destructive"
                      >
                        истёк
                      </Badge>
                    ) : null}
                  </p>
                  <p className="mt-0.5">
                    {promo.maxRedemptions === null
                      ? `Погашено ${promo.redemptionsCount} · без лимита`
                      : `Погашено ${promo.redemptionsCount} из ${promo.maxRedemptions}`}
                  </p>
                </div>

                <div className="flex flex-wrap items-center justify-start gap-2 md:justify-end">
                  <div className="flex items-center gap-2">
                    <Switch
                      checked={promo.isActive}
                      onCheckedChange={(checked) => void toggleActive(promo, checked)}
                      disabled={toggling}
                      aria-label={`Промокод ${promo.code} действует`}
                    />
                    <span className="text-xs text-muted-foreground">
                      {toggling ? (
                        <Loader2 className="size-3.5 animate-spin" aria-hidden />
                      ) : promo.isActive ? (
                        'действует'
                      ) : (
                        'выключен'
                      )}
                    </span>
                  </div>
                  <Button
                    type="button"
                    variant="ghost"
                    size="icon-sm"
                    onClick={() => openEdit(promo)}
                    aria-label={`Изменить промокод ${promo.code}`}
                  >
                    <Pencil className="size-4" />
                  </Button>
                  <Button
                    type="button"
                    variant="ghost"
                    size="icon-sm"
                    onClick={() => setDeleteTarget(promo)}
                    disabled={deleting}
                    aria-label={`Удалить промокод ${promo.code}`}
                  >
                    {deleting ? (
                      <Loader2 className="size-4 animate-spin" />
                    ) : (
                      <Trash2 className="size-4" />
                    )}
                  </Button>
                </div>
              </div>
            )
          })
        )}
      </div>

      <PromoCodeDialog promo={editing} open={dialogOpen} onOpenChange={setDialogOpen} />

      <ConfirmDialog
        open={deleteTarget !== null}
        onOpenChange={(open) => {
          if (!open) setDeleteTarget(null)
        }}
        title="Удалить промокод?"
        description={
          deleteTarget
            ? `Код ${deleteTarget.code} исчезнет из списка и перестанет применяться. Уже активированные скидки продолжат действовать до конца срока.`
            : undefined
        }
        confirmLabel="Удалить"
        destructive
        onConfirm={() => void handleDelete()}
        pending={deletePromo.isPending}
      />
    </div>
  )
}
