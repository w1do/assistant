import { MailWarning, Send, X } from 'lucide-react'
import { useState } from 'react'
import { toast } from 'sonner'

import { getErrorMessage } from '@/shared/api/errors'
import { Button } from '@/shared/ui/button'

import { useAuth } from '../auth-context'
import { useResendConfirmation } from '../hooks'

export function EmailVerificationBanner() {
  const { user } = useAuth()
  const resend = useResendConfirmation()
  const [dismissed, setDismissed] = useState(false)
  const [sent, setSent] = useState(false)

  if (!user || user.isEmailConfirmed !== false || dismissed) {
    return null
  }

  const handleResend = async () => {
    try {
      await resend.mutateAsync(user.email)
      setSent(true)
      toast.success('Письмо отправлено', {
        description: `Проверьте почту ${user.email}`,
      })
    } catch (error) {
      toast.error('Не удалось отправить письмо', {
        description: getErrorMessage(error),
      })
    }
  }

  return (
    <div
      role="status"
      className="mb-6 flex flex-col gap-3 rounded-2xl border border-warning/25 bg-warning/[0.08] px-4 py-3 backdrop-blur-xl sm:flex-row sm:items-center"
    >
      <span className="flex size-9 shrink-0 items-center justify-center rounded-xl border border-warning/25 bg-warning/10 text-warning">
        <MailWarning className="size-4" aria-hidden />
      </span>

      <div className="min-w-0 flex-1">
        <p className="text-sm font-medium text-foreground">Подтвердите email</p>
        <p className="mt-0.5 text-xs leading-relaxed text-muted-foreground">
          {sent
            ? `Письмо отправлено на ${user.email}. Проверьте входящие и папку «Спам».`
            : `Мы отправили ссылку на ${user.email}. Без подтверждения часть функций может быть недоступна.`}
        </p>
      </div>

      <div className="flex shrink-0 items-center gap-2">
        <Button
          size="sm"
          variant="outline"
          onClick={() => void handleResend()}
          disabled={resend.isPending}
        >
          <Send />
          {resend.isPending ? 'Отправляем…' : 'Отправить ещё раз'}
        </Button>
        <Button
          size="icon-sm"
          variant="ghost"
          onClick={() => setDismissed(true)}
          aria-label="Скрыть напоминание"
        >
          <X />
        </Button>
      </div>
    </div>
  )
}
