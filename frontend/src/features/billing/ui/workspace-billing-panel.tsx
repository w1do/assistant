import { zodResolver } from '@hookform/resolvers/zod'
import {
  BadgePercent,
  ChevronLeft,
  ChevronRight,
  Loader2,
  RefreshCw,
  Receipt,
  Sparkles,
  TriangleAlert,
  Wallet,
} from 'lucide-react'
import { useState } from 'react'
import { useForm } from 'react-hook-form'
import { toast } from 'sonner'

import { balanceTransactionKindLabels } from '@/entities/billing'
import { getErrorMessage, isApiError } from '@/shared/api/errors'
import { cn } from '@/shared/lib/cn'
import { formatDateTime } from '@/shared/lib/format'
import { formatMoney } from '@/shared/lib/money'
import { Badge } from '@/shared/ui/badge'
import { Button } from '@/shared/ui/button'
import { EmptyState } from '@/shared/ui/empty-state'
import { FieldHint } from '@/shared/ui/field-hint'
import { Input } from '@/shared/ui/input'
import { Label } from '@/shared/ui/label'
import { Skeleton } from '@/shared/ui/skeleton'

import { useActivatePromoCode, useBillingTransactions, useWorkspaceBilling } from '../hooks'
import { promoCodeSchema, type PromoCodeValues } from '../schemas'

const TRANSACTIONS_PAGE_SIZE = 20

function transactionSign(amountMinor: number): string {
  return amountMinor < 0 ? '−' : '+'
}

function transactionClass(amountMinor: number): string {
  return amountMinor < 0 ? 'text-foreground' : 'text-success'
}

interface WorkspaceBillingPanelProps {
  workspaceId: string
  canManagePromo: boolean
}

export function WorkspaceBillingPanel({
  workspaceId,
  canManagePromo,
}: WorkspaceBillingPanelProps) {
  const [page, setPage] = useState(1)
  const billingQuery = useWorkspaceBilling(workspaceId)
  const transactionsQuery = useBillingTransactions(workspaceId, page, TRANSACTIONS_PAGE_SIZE)
  const activatePromo = useActivatePromoCode(workspaceId)

  const form = useForm<PromoCodeValues>({
    resolver: zodResolver(promoCodeSchema),
    defaultValues: { code: '' },
  })

  const billing = billingQuery.data
  const transactions = transactionsQuery.data ?? []
  const hasNextPage = transactions.length === TRANSACTIONS_PAGE_SIZE

  const onSubmit = form.handleSubmit(async (values) => {
    try {
      const result = await activatePromo.mutateAsync(values.code)
      form.resetField('code', { defaultValue: '' })
      toast.success('Промокод применён', {
        description: result.discount
          ? `Цена запроса со скидкой ${result.discount.percent}%: ${formatMoney(result.priceMinor)}`
          : 'Скидка начнёт действовать со следующего запроса',
      })
    } catch (error) {
      toast.error('Промокод не применён', {
        description:
          isApiError(error) && error.code === 'promo_code_invalid'
            ? 'Код не найден, отключён или даёт бонус к пополнению — такой код активируют при пополнении.'
            : getErrorMessage(error),
      })
    }
  })

  if (billingQuery.isPending) {
    return (
      <div className="space-y-4" aria-busy="true">
        <Skeleton className="h-24 w-full rounded-2xl" />
        <Skeleton className="h-40 w-full rounded-2xl" />
      </div>
    )
  }

  if (billingQuery.isError || !billing) {
    return (
      <EmptyState
        icon={TriangleAlert}
        title="Не удалось загрузить баланс"
        description={getErrorMessage(billingQuery.error)}
        action={
          <Button
            variant="outline"
            onClick={() => void billingQuery.refetch()}
            disabled={billingQuery.isFetching}
          >
            <RefreshCw className={billingQuery.isFetching ? 'animate-spin' : undefined} />
            Повторить
          </Button>
        }
      />
    )
  }

  return (
    <div className="space-y-6">
      <div className="grid gap-3 sm:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
        <div className="rounded-2xl border border-white/10 bg-white/[0.03] px-4 py-3">
          <p className="flex items-center gap-1.5 text-xs text-muted-foreground">
            <Wallet className="size-3.5" aria-hidden />
            Баланс аккаунта
          </p>
          <p className="mt-1 text-2xl font-semibold tracking-tight text-foreground">
            {formatMoney(billing.balanceMinor)}
          </p>
          <p className="mt-1 text-xs text-muted-foreground">
            {billing.balanceMinor > 0
              ? 'Списывается за каждый успешный ответ ассистента'
              : 'Ответы блокируются: пополните баланс у администратора платформы'}
          </p>
        </div>

        <div className="rounded-2xl border border-white/10 bg-white/[0.03] px-4 py-3">
          <p className="flex items-center gap-1.5 text-xs text-muted-foreground">
            <Receipt className="size-3.5" aria-hidden />
            Стоимость запроса
          </p>
          <p className="mt-1 text-2xl font-semibold tracking-tight text-foreground">
            {formatMoney(billing.priceMinor)}
          </p>
          {billing.discount ? (
            <p className="mt-1 flex flex-wrap items-center gap-1.5 text-xs text-muted-foreground">
              <Badge
                variant="outline"
                className="rounded-full border-primary/30 bg-primary/12 px-2 py-0.5 text-[11px] text-foreground"
              >
                <BadgePercent className="size-3" aria-hidden />
                {billing.discount.code}: −{billing.discount.percent}%
              </Badge>
              <span>
                базовая {formatMoney(billing.requestPriceMinor)}
                {billing.discount.until ? ` · до ${formatDateTime(billing.discount.until)}` : ''}
              </span>
            </p>
          ) : (
            <p className="mt-1 text-xs text-muted-foreground">
              Цена платформы без скидки. Промокод на скидку применяется здесь.
            </p>
          )}
        </div>
      </div>

      {canManagePromo ? (
        <form onSubmit={onSubmit} className="space-y-3 border-t border-white/8 pt-5" noValidate>
          <div className="space-y-2">
            <Label htmlFor="workspace-promo-code">Промокод на скидку</Label>
            <div className="flex flex-wrap gap-2">
              <Input
                id="workspace-promo-code"
                autoComplete="off"
                placeholder="SALE2026"
                className="max-w-[240px] font-mono uppercase"
                aria-invalid={Boolean(form.formState.errors.code)}
                {...form.register('code')}
              />
              <Button type="submit" variant="outline" disabled={activatePromo.isPending}>
                {activatePromo.isPending ? <Loader2 className="animate-spin" /> : <Sparkles />}
                Применить
              </Button>
            </div>
            {form.formState.errors.code ? (
              <p className="text-xs text-destructive">{form.formState.errors.code.message}</p>
            ) : (
              <FieldHint className="mt-0">
                Скидка действует на все запросы аккаунта до конца срока промокода.
              </FieldHint>
            )}
          </div>
        </form>
      ) : (
        <FieldHint className="mt-0 border-t border-white/8 pt-4">
          Промокод активирует владелец проекта.
        </FieldHint>
      )}

      <div className="border-t border-white/8 pt-5">
        <div className="mb-3 flex items-center justify-between gap-3">
          <h4 className="text-sm font-medium text-foreground">История операций</h4>
          {transactionsQuery.isFetching ? (
            <span className="flex items-center gap-1.5 text-xs text-muted-foreground">
              <Loader2 className="size-3.5 animate-spin" aria-hidden />
              Обновляем…
            </span>
          ) : null}
        </div>

        {transactionsQuery.isPending ? (
          <div className="space-y-2" aria-busy="true">
            {Array.from({ length: 3 }).map((_, index) => (
              <div key={index} className="flex items-center gap-3 px-1 py-2">
                <Skeleton className="h-3.5 w-32" />
                <Skeleton className="h-3.5 flex-1" />
                <Skeleton className="h-3.5 w-20" />
              </div>
            ))}
          </div>
        ) : transactionsQuery.isError ? (
          <EmptyState
            compact
            icon={TriangleAlert}
            title="Не удалось загрузить операции"
            description={getErrorMessage(transactionsQuery.error)}
            action={
              <Button
                size="sm"
                variant="outline"
                onClick={() => void transactionsQuery.refetch()}
                disabled={transactionsQuery.isFetching}
              >
                <RefreshCw className={transactionsQuery.isFetching ? 'animate-spin' : undefined} />
                Повторить
              </Button>
            }
          />
        ) : transactions.length === 0 ? (
          page > 1 ? (
            <EmptyState
              compact
              icon={Receipt}
              title="Больше записей нет"
              description="На этой странице операций ничего нет — вернитесь к предыдущей."
              action={
                <Button
                  size="sm"
                  variant="outline"
                  onClick={() => setPage((current) => Math.max(1, current - 1))}
                >
                  <ChevronLeft />
                  Назад
                </Button>
              }
            />
          ) : (
            <EmptyState
              compact
              icon={Receipt}
              title="Операций пока нет"
              description="Пополнения, бонусы и списания за запросы появятся здесь."
            />
          )
        ) : (
          <ul className="divide-y divide-white/[0.06]">
            {transactions.map((transaction) => (
              <li
                key={transaction.id}
                className="flex flex-wrap items-center gap-3 px-1 py-3"
              >
                <div className="min-w-0 flex-1">
                  <p className="flex flex-wrap items-center gap-2 text-sm text-foreground">
                    {balanceTransactionKindLabels[transaction.kind]}
                    {transaction.comment ? (
                      <span className="text-xs text-muted-foreground">{transaction.comment}</span>
                    ) : null}
                  </p>
                  <p className="mt-0.5 text-xs text-muted-foreground">
                    {formatDateTime(transaction.createdAt)}
                    {transaction.kind === 'charge' && transaction.priceMinor !== null
                      ? ` · цена ${formatMoney(transaction.priceMinor)}`
                      : ''}
                  </p>
                </div>
                <div className="text-right">
                  <p
                    className={cn(
                      'text-sm font-medium',
                      transactionClass(transaction.amountMinor),
                    )}
                  >
                    {transactionSign(transaction.amountMinor)}
                    {formatMoney(Math.abs(transaction.amountMinor))}
                  </p>
                  <p className="text-xs text-muted-foreground">
                    остаток {formatMoney(transaction.balanceAfterMinor)}
                  </p>
                </div>
              </li>
            ))}
          </ul>
        )}

        {transactions.length > 0 || page > 1 ? (
          <div className="mt-3 flex items-center justify-between gap-3">
            <span className="text-xs text-muted-foreground">Страница {page}</span>
            <div className="flex items-center gap-2">
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => setPage((current) => Math.max(1, current - 1))}
                disabled={page === 1 || transactionsQuery.isFetching}
                aria-label="Предыдущая страница операций"
              >
                <ChevronLeft />
                Назад
              </Button>
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => setPage((current) => current + 1)}
                disabled={!hasNextPage || transactionsQuery.isFetching}
                aria-label="Следующая страница операций"
              >
                Дальше
                <ChevronRight />
              </Button>
            </div>
          </div>
        ) : null}
      </div>
    </div>
  )
}
