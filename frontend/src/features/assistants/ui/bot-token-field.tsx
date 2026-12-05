import { CheckCircle2, CircleAlert, Loader2 } from 'lucide-react'
import { useState } from 'react'

import { getErrorMessage } from '@/shared/api/errors'
import { Button } from '@/shared/ui/button'
import { FieldHint } from '@/shared/ui/field-hint'
import { Input } from '@/shared/ui/input'

import { useValidateBotToken } from '../hooks'

interface BotTokenFieldProps {
  id?: string
  workspaceId: string
  assistantId?: string
  value: string
  onChange: (value: string) => void
  disabled?: boolean
  invalid?: boolean
  maskedToken?: string | null
  autoComplete?: string
}

export function BotTokenField({
  id,
  workspaceId,
  assistantId,
  value,
  onChange,
  disabled = false,
  invalid = false,
  maskedToken,
  autoComplete = 'off',
}: BotTokenFieldProps) {
  const validate = useValidateBotToken(workspaceId, assistantId)
  const [lastAttempt, setLastAttempt] = useState<{ token: string; ok: boolean } | null>(null)

  const result = validate.data
  const currentAttempt = lastAttempt?.token === value.trim() ? lastAttempt : null
  const isValidated = Boolean(currentAttempt?.ok)

  const handleValidate = async () => {
    const token = value.trim()
    if (!token) return
    try {
      const next = await validate.mutateAsync(token)
      setLastAttempt({ token, ok: next.ok })
    } catch {
      setLastAttempt({ token, ok: false })
    }
  }

  return (
    <div className="space-y-2">
      <div className="flex flex-col gap-2 sm:flex-row">
        <Input
          id={id}
          type="text"
          value={value}
          onChange={(event) => onChange(event.target.value)}
          disabled={disabled}
          autoComplete={autoComplete}
          spellCheck={false}
          placeholder="123456789:AAH..."
          aria-invalid={invalid}
          className="font-mono text-xs sm:text-sm"
        />
        <Button
          type="button"
          variant="outline"
          onClick={() => void handleValidate()}
          disabled={disabled || validate.isPending || !value.trim()}
          className="shrink-0"
        >
          {validate.isPending ? <Loader2 className="animate-spin" /> : null}
          Проверить
        </Button>
      </div>

      {maskedToken ? (
        <FieldHint className="mt-1">
          Текущий токен: <span className="font-mono">{maskedToken}</span>. Оставьте поле пустым,
          чтобы не менять.
        </FieldHint>
      ) : null}

      {isValidated ? (
        <p className="flex items-center gap-1.5 text-xs text-success">
          <CheckCircle2 className="size-3.5 shrink-0" aria-hidden />
          Токен принят Telegram
          {result?.botUsername ? ` · @${result.botUsername}` : ''}
        </p>
      ) : null}

      {validate.isError ? (
        <FieldHint tone="error" className="mt-1">
          {getErrorMessage(validate.error, 'Не удалось проверить токен')}
        </FieldHint>
      ) : null}

      {currentAttempt && !currentAttempt.ok ? (
        <p className="flex items-start gap-1.5 text-xs text-destructive">
          <CircleAlert className="mt-0.5 size-3.5 shrink-0" aria-hidden />
          {result?.error || 'Telegram не принял токен. Проверьте значение у @BotFather'}
        </p>
      ) : null}
    </div>
  )
}
