import { zodResolver } from '@hookform/resolvers/zod'
import { Loader2, RefreshCw, Save, TriangleAlert } from 'lucide-react'
import { useForm } from 'react-hook-form'
import { toast } from 'sonner'

import { getErrorMessage } from '@/shared/api/errors'
import { formatDateTime } from '@/shared/lib/format'
import { formatMoney, formatRublesInput, parseRublesToMinor } from '@/shared/lib/money'
import { Button } from '@/shared/ui/button'
import { EmptyState } from '@/shared/ui/empty-state'
import { FieldHint } from '@/shared/ui/field-hint'
import { Input } from '@/shared/ui/input'
import { Label } from '@/shared/ui/label'
import { Skeleton } from '@/shared/ui/skeleton'

import { useBillingSettings, useUpdateRequestPrice } from '../hooks'
import { billingPriceSchema, type BillingPriceValues } from '../schemas'

export function BillingPriceForm() {
  const settingsQuery = useBillingSettings()
  const updatePrice = useUpdateRequestPrice()
  const settings = settingsQuery.data

  const form = useForm<BillingPriceValues>({
    resolver: zodResolver(billingPriceSchema),
    values: { price: settings ? formatRublesInput(settings.requestPriceMinor) : '' },
  })

  const onSubmit = form.handleSubmit(async (values) => {
    const minor = parseRublesToMinor(values.price)
    if (minor === null) {
      return
    }

    try {
      await updatePrice.mutateAsync(minor)
      toast.success('Цена запроса обновлена', { description: formatMoney(minor) })
    } catch (error) {
      toast.error('Не удалось сохранить цену', { description: getErrorMessage(error) })
    }
  })

  if (settingsQuery.isPending) {
    return <Skeleton className="h-40 w-full rounded-2xl" />
  }

  if (settingsQuery.isError || !settings) {
    return (
      <EmptyState
        compact
        icon={TriangleAlert}
        title="Не удалось загрузить настройку цены"
        description={getErrorMessage(settingsQuery.error)}
        action={
          <Button
            size="sm"
            variant="outline"
            onClick={() => void settingsQuery.refetch()}
            disabled={settingsQuery.isFetching}
          >
            <RefreshCw className={settingsQuery.isFetching ? 'animate-spin' : undefined} />
            Повторить
          </Button>
        }
      />
    )
  }

  return (
    <form onSubmit={onSubmit} className="max-w-md space-y-4" noValidate>
      <div className="space-y-2">
        <Label htmlFor="admin-request-price">Стоимость одного запроса, ₽</Label>
        <Input
          id="admin-request-price"
          inputMode="decimal"
          autoComplete="off"
          aria-invalid={Boolean(form.formState.errors.price)}
          {...form.register('price')}
        />
        {form.formState.errors.price ? (
          <p className="text-xs text-destructive">{form.formState.errors.price.message}</p>
        ) : (
          <FieldHint className="mt-0">
            Списывается за каждый успешный ответ во всех каналах. Применяется к новым запросам
            сразу после сохранения.
          </FieldHint>
        )}
      </div>

      <p className="text-xs text-muted-foreground">
        Последнее изменение:{' '}
        {settings.updatedAt ? formatDateTime(settings.updatedAt) : 'ещё не сохраняли'}
      </p>

      <Button type="submit" disabled={updatePrice.isPending}>
        {updatePrice.isPending ? <Loader2 className="animate-spin" /> : <Save />}
        Сохранить
      </Button>
    </form>
  )
}
