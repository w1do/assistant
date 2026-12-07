import { zodResolver } from '@hookform/resolvers/zod'
import { Loader2 } from 'lucide-react'
import { Controller, useForm, useWatch } from 'react-hook-form'
import { toast } from 'sonner'

import { promoCodeKindLabels } from '@/entities/billing'
import type { PromoCode, PromoCodeKind } from '@/entities/billing'
import { getErrorMessage, isApiError } from '@/shared/api/errors'
import { Button } from '@/shared/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/shared/ui/dialog'
import { FieldHint } from '@/shared/ui/field-hint'
import { Input } from '@/shared/ui/input'
import { Label } from '@/shared/ui/label'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/shared/ui/select'
import { Switch } from '@/shared/ui/switch'

import { useCreatePromoCode, useUpdatePromoCode } from '../hooks'
import { promoCodeCreateSchema, type PromoCodeCreateValues } from '../schemas'

const PROMO_KINDS: PromoCodeKind[] = ['bonus', 'discount']

interface PromoCodeDialogProps {
  promo: PromoCode | null
  open: boolean
  onOpenChange: (open: boolean) => void
}

function toDateInputValue(value: string | null): string {
  if (!value) {
    return ''
  }

  const date = new Date(value)
  if (Number.isNaN(date.getTime())) {
    return ''
  }

  const month = String(date.getMonth() + 1).padStart(2, '0')
  const day = String(date.getDate()).padStart(2, '0')
  return `${date.getFullYear()}-${month}-${day}`
}

function toFormValues(promo: PromoCode | null): PromoCodeCreateValues {
  return {
    code: promo?.code ?? '',
    kind: promo?.kind ?? 'bonus',
    percent: promo ? String(promo.percent) : '',
    discountDays: promo?.discountDays ? String(promo.discountDays) : '',
    expiresAt: toDateInputValue(promo?.expiresAt ?? null),
    maxRedemptions: promo?.maxRedemptions ? String(promo.maxRedemptions) : '',
    isActive: promo?.isActive ?? true,
  }
}

function toExpiresAtIso(value: string): string | null {
  if (!value) {
    return null
  }

  const date = new Date(`${value}T23:59:59`)
  return Number.isNaN(date.getTime()) ? null : date.toISOString()
}

export function PromoCodeDialog({ promo, open, onOpenChange }: PromoCodeDialogProps) {
  const createPromo = useCreatePromoCode()
  const updatePromo = useUpdatePromoCode()
  const pending = createPromo.isPending || updatePromo.isPending

  const form = useForm<PromoCodeCreateValues>({
    resolver: zodResolver(promoCodeCreateSchema),
    values: toFormValues(promo),
  })

  const kind = useWatch({ control: form.control, name: 'kind' })

  const onSubmit = form.handleSubmit(async (values) => {
    const expiresAt = values.expiresAt
      ? promo?.expiresAt && toDateInputValue(promo.expiresAt) === values.expiresAt
        ? promo.expiresAt
        : toExpiresAtIso(values.expiresAt)
      : null

    const payload = {
      code: values.code.trim().toUpperCase(),
      kind: values.kind,
      percent: Number(values.percent),
      discountDays: values.kind === 'discount' && values.discountDays
        ? Number(values.discountDays)
        : null,
      expiresAt,
      maxRedemptions: values.maxRedemptions ? Number(values.maxRedemptions) : null,
      isActive: values.isActive,
    }

    try {
      if (promo) {
        await updatePromo.mutateAsync({ promoId: promo.id, payload })
        toast.success('Промокод обновлён', { description: payload.code })
      } else {
        await createPromo.mutateAsync(payload)
        toast.success('Промокод создан', { description: payload.code })
      }
      onOpenChange(false)
    } catch (error) {
      toast.error(promo ? 'Не удалось обновить промокод' : 'Не удалось создать промокод', {
        description:
          isApiError(error) && error.status === 409
            ? 'Промокод с таким кодом уже существует'
            : getErrorMessage(error),
      })
    }
  })

  return (
    <Dialog
      open={open}
      onOpenChange={(nextOpen) => {
        if (!pending) {
          onOpenChange(nextOpen)
        }
      }}
    >
      <DialogContent className="glass-panel gap-5 border-white/12 sm:max-w-md">
        <DialogHeader className="gap-2">
          <DialogTitle>{promo ? 'Изменить промокод' : 'Новый промокод'}</DialogTitle>
          <DialogDescription>
            {promo
              ? 'Изменения действуют только на следующие применения кода.'
              : 'Бонус добавляется к пополнению, скидка уменьшает стоимость запроса на срок действия.'}
          </DialogDescription>
        </DialogHeader>

        <form onSubmit={onSubmit} className="space-y-4" noValidate>
          <div className="grid gap-4 sm:grid-cols-2">
            <div className="space-y-2">
              <Label htmlFor="promo-code">Код</Label>
              <Input
                id="promo-code"
                autoComplete="off"
                placeholder="BONUS25"
                className="font-mono uppercase"
                aria-invalid={Boolean(form.formState.errors.code)}
                {...form.register('code')}
              />
              {form.formState.errors.code ? (
                <p className="text-xs text-destructive">{form.formState.errors.code.message}</p>
              ) : null}
            </div>

            <div className="space-y-2">
              <Label htmlFor="promo-kind">Тип</Label>
              <Controller
                control={form.control}
                name="kind"
                render={({ field }) => (
                  <Select
                    value={field.value}
                    onValueChange={(value) => field.onChange(value as PromoCodeKind)}
                  >
                    <SelectTrigger id="promo-kind" className="w-full">
                      <SelectValue placeholder="Тип промокода" />
                    </SelectTrigger>
                    <SelectContent>
                      {PROMO_KINDS.map((item) => (
                        <SelectItem key={item} value={item}>
                          {promoCodeKindLabels[item]}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                )}
              />
            </div>
          </div>

          <div className="grid gap-4 sm:grid-cols-2">
            <div className="space-y-2">
              <Label htmlFor="promo-percent">Процент, %</Label>
              <Input
                id="promo-percent"
                inputMode="numeric"
                autoComplete="off"
                aria-invalid={Boolean(form.formState.errors.percent)}
                {...form.register('percent')}
              />
              {form.formState.errors.percent ? (
                <p className="text-xs text-destructive">{form.formState.errors.percent.message}</p>
              ) : null}
            </div>

            {kind === 'discount' ? (
              <div className="space-y-2">
                <Label htmlFor="promo-days">Срок скидки, дней</Label>
                <Input
                  id="promo-days"
                  inputMode="numeric"
                  autoComplete="off"
                  aria-invalid={Boolean(form.formState.errors.discountDays)}
                  {...form.register('discountDays')}
                />
                {form.formState.errors.discountDays ? (
                  <p className="text-xs text-destructive">
                    {form.formState.errors.discountDays.message}
                  </p>
                ) : (
                  <FieldHint className="mt-0">Пусто — скидка бессрочная.</FieldHint>
                )}
              </div>
            ) : null}
          </div>

          <div className="grid gap-4 sm:grid-cols-2">
            <div className="space-y-2">
              <Label htmlFor="promo-expires-at">Действует до</Label>
              <Input
                id="promo-expires-at"
                type="date"
                autoComplete="off"
                aria-invalid={Boolean(form.formState.errors.expiresAt)}
                {...form.register('expiresAt')}
              />
              {form.formState.errors.expiresAt ? (
                <p className="text-xs text-destructive">{form.formState.errors.expiresAt.message}</p>
              ) : (
                <FieldHint className="mt-0">Пусто — без ограничения по дате.</FieldHint>
              )}
            </div>

            <div className="space-y-2">
              <Label htmlFor="promo-max-redemptions">Лимит погашений</Label>
              <Input
                id="promo-max-redemptions"
                inputMode="numeric"
                autoComplete="off"
                placeholder="Без лимита"
                aria-invalid={Boolean(form.formState.errors.maxRedemptions)}
                {...form.register('maxRedemptions')}
              />
              {form.formState.errors.maxRedemptions ? (
                <p className="text-xs text-destructive">
                  {form.formState.errors.maxRedemptions.message}
                </p>
              ) : (
                <FieldHint className="mt-0">Пусто — без лимита погашений.</FieldHint>
              )}
            </div>
          </div>

          <div className="flex items-center justify-between gap-3 rounded-xl border border-white/8 px-3 py-2.5">
            <div>
              <p className="text-sm text-foreground">Промокод действует</p>
              <p className="text-xs text-muted-foreground">
                Отключённый код не применяется, но остаётся в списке.
              </p>
            </div>
            <Controller
              control={form.control}
              name="isActive"
              render={({ field }) => (
                <Switch
                  checked={field.value}
                  onCheckedChange={field.onChange}
                  aria-label="Промокод действует"
                />
              )}
            />
          </div>

          <FieldHint className="mt-0">
            Промокод хранится в верхнем регистре; при применении регистр не важен.
          </FieldHint>

          <DialogFooter className="gap-2">
            <Button
              type="button"
              variant="ghost"
              onClick={() => onOpenChange(false)}
              disabled={pending}
            >
              Отмена
            </Button>
            <Button type="submit" disabled={pending}>
              {pending ? <Loader2 className="animate-spin" /> : null}
              {promo ? 'Сохранить' : 'Создать'}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}
