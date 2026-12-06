import { CircleAlert, Loader2, Send } from 'lucide-react'
import { useState } from 'react'
import { toast } from 'sonner'

import { webhookStatusLabels, type WebhookStatus } from '@/entities/assistant'
import { getErrorMessage } from '@/shared/api/errors'
import { Button } from '@/shared/ui/button'
import { FieldHint } from '@/shared/ui/field-hint'

import { useTestTelegram } from '../hooks'

interface TelegramTestState {
  delivered: number[]
  failed: { chatId: number; error: string }[]
  webhookUrl: string | null
  pendingUpdateCount: number
  lastErrorMessage: string | null
  webhookStatus: WebhookStatus
}

export function TelegramTestButton({
  workspaceId,
  assistantId,
}: {
  workspaceId: string
  assistantId: string
}) {
  const testTelegram = useTestTelegram(workspaceId, assistantId)
  const [result, setResult] = useState<TelegramTestState | null>(null)

  const handleClick = async () => {
    setResult(null)
    try {
      const next = await testTelegram.mutateAsync()
      setResult({
        delivered: next.deliveredTo,
        failed: next.failed,
        webhookUrl: next.webhookUrl,
        pendingUpdateCount: next.pendingUpdateCount,
        lastErrorMessage: next.lastErrorMessage,
        webhookStatus: next.webhookStatus,
      })

      if (next.webhookStatus === 'error') {
        toast.warning('Telegram не подтвердил адрес вебхука', {
          description: 'Сравните адрес вебхука ниже с TELEGRAM_WEBHOOK_BASE_URL',
        })
      } else if (next.ok) {
        toast.success('Тестовое сообщение отправлено', {
          description: `Доставлено администраторам: ${next.deliveredTo.length}`,
        })
      } else if (next.deliveredTo.length > 0) {
        toast.warning('Сообщение доставлено не всем', {
          description: `Ошибок: ${next.failed.length}`,
        })
      } else {
        toast.error('Telegram не принял сообщение', {
          description: 'Проверьте, что администраторы начинали диалог с ботом',
        })
      }
    } catch (error) {
      toast.error('Не удалось проверить доставку', {
        description: getErrorMessage(error),
      })
    }
  }

  return (
    <div className="space-y-1.5">
      <Button
        type="button"
        variant="outline"
        onClick={() => void handleClick()}
        disabled={testTelegram.isPending}
      >
        {testTelegram.isPending ? <Loader2 className="animate-spin" /> : <Send />}
        Проверить в Telegram
      </Button>

      {result ? (
        <div className="space-y-1.5">
          <p className="text-xs text-muted-foreground">
            Доставлено:{' '}
            {result.delivered.length > 0 ? result.delivered.join(', ') : 'получателей нет'}
          </p>
          <p className="text-xs text-muted-foreground">
            Адрес вебхука: {result.webhookUrl ?? 'не удалось получить'}
          </p>
          <p className="text-xs text-muted-foreground">
            Апдейтов в очереди: {result.pendingUpdateCount}
          </p>
          <p
            className={
              result.webhookStatus === 'error'
                ? 'text-xs text-destructive'
                : 'text-xs text-muted-foreground'
            }
          >
            Статус вебхука: {webhookStatusLabels[result.webhookStatus]}
          </p>
          {result.lastErrorMessage ? (
            <p className="flex items-start gap-1.5 text-xs text-destructive">
              <CircleAlert className="mt-0.5 size-3.5 shrink-0" aria-hidden />
              <span>Ошибка доставки: {result.lastErrorMessage}</span>
            </p>
          ) : null}
          {result.failed.length > 0 ? (
            <ul className="space-y-1">
              {result.failed.map((failure) => (
                <li
                  key={failure.chatId}
                  className="flex items-start gap-1.5 text-xs text-destructive"
                >
                  <CircleAlert className="mt-0.5 size-3.5 shrink-0" aria-hidden />
                  <span>
                    ID {failure.chatId}: {failure.error}
                  </span>
                </li>
              ))}
            </ul>
          ) : null}
        </div>
      ) : (
        <FieldHint className="mt-1">
          Отправит тестовое сообщение ID администраторов через самого бота. Администраторы должны
          были начать с ним диалог.
        </FieldHint>
      )}
    </div>
  )
}
