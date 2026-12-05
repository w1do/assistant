import { zodResolver } from '@hookform/resolvers/zod'
import { Loader2, Save } from 'lucide-react'
import { Controller, useForm, useWatch } from 'react-hook-form'
import { toast } from 'sonner'

import type { Assistant } from '@/entities/assistant'
import { getErrorMessage } from '@/shared/api/errors'
import { Button } from '@/shared/ui/button'
import { FieldHint } from '@/shared/ui/field-hint'
import { Input } from '@/shared/ui/input'
import { Label } from '@/shared/ui/label'
import { Switch } from '@/shared/ui/switch'
import { Textarea } from '@/shared/ui/textarea'

import { useUpdateAssistant } from '../hooks'
import { assistantReactivationSchema, type AssistantReactivationValues } from '../schemas'

const DEFAULT_TEXT =
  'Здравствуйте! Давно не общались — могу ли я чем-то помочь? Если вопрос ещё актуален, напишите его здесь.'

interface ReactivationFormProps {
  workspaceId: string
  assistant: Assistant
  canManage: boolean
}

export function AssistantReactivationForm({
  workspaceId,
  assistant,
  canManage,
}: ReactivationFormProps) {
  const updateAssistant = useUpdateAssistant(workspaceId, assistant.id)
  const form = useForm<AssistantReactivationValues>({
    resolver: zodResolver(assistantReactivationSchema),
    values: {
      enabled: assistant.reactivationEnabled,
      days: assistant.reactivationDays ?? 14,
      text: assistant.reactivationText ?? DEFAULT_TEXT,
    },
  })

  const enabled = useWatch({ control: form.control, name: 'enabled' })
  const text = useWatch({ control: form.control, name: 'text' }) ?? ''

  const onSubmit = form.handleSubmit(async (values) => {
    try {
      await updateAssistant.mutateAsync({
        reactivationEnabled: values.enabled,
        reactivationDays: values.days,
        reactivationText: values.text,
      })
      toast.success('Настройки реактивации сохранены')
    } catch (error) {
      toast.error('Не удалось сохранить настройки', { description: getErrorMessage(error) })
    }
  })

  return (
    <form onSubmit={onSubmit} className="space-y-6" noValidate>
      <Controller
        control={form.control}
        name="enabled"
        render={({ field }) => (
          <div className="flex items-start justify-between gap-4 rounded-2xl border border-white/10 bg-white/[0.03] p-4">
            <div>
              <p className="text-sm font-medium text-foreground">Реактивация «не писал N дней»</p>
              <p className="mt-1 max-w-lg text-xs leading-relaxed text-muted-foreground">
                Ассистент сам отправит сообщение пользователям Telegram, которые давно не писали, и
                предложит продолжить диалог.
              </p>
            </div>
            <Switch
              checked={field.value}
              onCheckedChange={field.onChange}
              disabled={!canManage}
              aria-label="Включить реактивацию"
            />
          </div>
        )}
      />

      <div className="grid gap-4 sm:grid-cols-[140px_minmax(0,1fr)]">
        <div className="space-y-2">
          <Label htmlFor="reactivation-days">Через, дней</Label>
          <Input
            id="reactivation-days"
            type="number"
            min={1}
            max={365}
            inputMode="numeric"
            disabled={!canManage || !enabled}
            aria-invalid={Boolean(form.formState.errors.days)}
            {...form.register('days', { valueAsNumber: true })}
          />
          {form.formState.errors.days ? (
            <p className="text-xs text-destructive">{form.formState.errors.days.message}</p>
          ) : (
            <FieldHint className="mt-0">От 1 до 365 дней.</FieldHint>
          )}
        </div>

        <div className="space-y-2">
          <div className="flex items-center justify-between">
            <Label htmlFor="reactivation-text">Текст сообщения</Label>
            <span className="text-xs text-muted-foreground">{text.length} / 1000</span>
          </div>
          <Textarea
            id="reactivation-text"
            rows={4}
            disabled={!canManage || !enabled}
            aria-invalid={Boolean(form.formState.errors.text)}
            {...form.register('text')}
          />
          {form.formState.errors.text ? (
            <p className="text-xs text-destructive">{form.formState.errors.text.message}</p>
          ) : (
            <FieldHint className="mt-0">
              Сообщение уйдёт от имени бота. Учитывайте блокировки и частоту рассылок.
            </FieldHint>
          )}
        </div>
      </div>

      {!canManage ? (
        <FieldHint tone="error" className="mt-0">
          Ваша роль — «Редактор»: настройки доступны только для чтения.
        </FieldHint>
      ) : null}

      <div className="border-t border-white/8 pt-5">
        <Button type="submit" disabled={!canManage || updateAssistant.isPending}>
          {updateAssistant.isPending ? <Loader2 className="animate-spin" /> : <Save />}
          Сохранить
        </Button>
      </div>
    </form>
  )
}
