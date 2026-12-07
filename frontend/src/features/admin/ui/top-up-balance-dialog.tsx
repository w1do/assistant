import { zodResolver } from '@hookform/resolvers/zod'
import { Loader2, Wallet } from 'lucide-react'
import { useState } from 'react'
import { useForm } from 'react-hook-form'
import { toast } from 'sonner'

import type { AdminAccount } from '@/entities/billing'
import { getErrorMessage } from '@/shared/api/errors'
import { formatMoney, parseRublesToMinor } from '@/shared/lib/money'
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
import { Textarea } from '@/shared/ui/textarea'

import { useTopUpBalance } from '../hooks'
import { topUpSchema, type TopUpValues } from '../schemas'

interface TopUpBalanceDialogProps {
  account: AdminAccount | null
  onClose: () => void
}

export function TopUpBalanceDialog({ account, onClose }: TopUpBalanceDialogProps) {
  const topUp = useTopUpBalance()
  const [idempotencyKey, setIdempotencyKey] = useState(() => crypto.randomUUID())

  const form = useForm<TopUpValues>({
    resolver: zodResolver(topUpSchema),
    defaultValues: { amount: '', promoCode: '', comment: '' },
  })

  const handleClose = () => {
    form.reset()
    setIdempotencyKey(crypto.randomUUID())
    onClose()
  }

  const onSubmit = form.handleSubmit(async (values) => {
    if (!account) {
      return
    }

    const amountMinor = parseRublesToMinor(values.amount)
    if (amountMinor === null) {
      return
    }

    try {
      const result = await topUp.mutateAsync({
        workspaceId: account.workspaceId,
        payload: {
          amountMinor,
          promoCode: values.promoCode.trim() || null,
          comment: values.comment.trim() || null,
          idempotencyKey,
        },
      })
      toast.success(`Баланс «${account.name}» пополнен`, {
        description: result.bonusMinor > 0
          ? `Зачислено ${formatMoney(result.creditedMinor)}, из них бонус ${formatMoney(result.bonusMinor)}. Новый баланс: ${formatMoney(result.balanceMinor)}`
          : `Новый баланс: ${formatMoney(result.balanceMinor)}`,
      })
      handleClose()
    } catch (error) {
      toast.error('Не удалось пополнить баланс', { description: getErrorMessage(error) })
    }
  })

  if (!account) {
    return null
  }

  return (
    <Dialog
      open
      onOpenChange={(open) => {
        if (!open && !topUp.isPending) {
          handleClose()
        }
      }}
    >
      <DialogContent className="glass-panel gap-5 border-white/12 sm:max-w-md">
        <DialogHeader className="gap-2">
          <DialogTitle className="flex items-center gap-2">
            <Wallet className="size-4 text-primary" aria-hidden />
            Начислить баланс
          </DialogTitle>
          <DialogDescription>
            {account.name} · текущий баланс {formatMoney(account.balanceMinor)}
          </DialogDescription>
        </DialogHeader>

        <form onSubmit={onSubmit} className="space-y-4" noValidate>
          <div className="space-y-2">
            <Label htmlFor="top-up-amount">Сумма, ₽</Label>
            <Input
              id="top-up-amount"
              inputMode="decimal"
              autoComplete="off"
              autoFocus
              aria-invalid={Boolean(form.formState.errors.amount)}
              {...form.register('amount')}
            />
            {form.formState.errors.amount ? (
              <p className="text-xs text-destructive">{form.formState.errors.amount.message}</p>
            ) : null}
          </div>

          <div className="space-y-2">
            <Label htmlFor="top-up-promo">Промокод на бонус</Label>
            <Input
              id="top-up-promo"
              autoComplete="off"
              placeholder="Необязательно"
              className="font-mono uppercase"
              {...form.register('promoCode')}
            />
            {form.formState.errors.promoCode ? (
              <p className="text-xs text-destructive">{form.formState.errors.promoCode.message}</p>
            ) : (
              <FieldHint className="mt-0">
                Промокод типа «бонус к пополнению» добавит процент к сумме.
              </FieldHint>
            )}
          </div>

          <div className="space-y-2">
            <Label htmlFor="top-up-comment">Комментарий</Label>
            <Textarea
              id="top-up-comment"
              placeholder="Например: оплата по счёту №14"
              className="min-h-16"
              {...form.register('comment')}
            />
          </div>

          <DialogFooter className="gap-2">
            <Button type="button" variant="ghost" onClick={handleClose} disabled={topUp.isPending}>
              Отмена
            </Button>
            <Button type="submit" disabled={topUp.isPending}>
              {topUp.isPending ? <Loader2 className="animate-spin" /> : null}
              Начислить
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}
