import { ShieldCheck } from 'lucide-react'
import { Controller, useWatch, type UseFormReturn } from 'react-hook-form'

import { defaultBlockedTopics } from '@/entities/assistant'
import { FieldHint } from '@/shared/ui/field-hint'
import { Label } from '@/shared/ui/label'
import { Switch } from '@/shared/ui/switch'
import { Textarea } from '@/shared/ui/textarea'

import {
  BLOCKED_TOPICS_MAX_COUNT,
  BLOCKED_TOPIC_MAX_LENGTH,
  TOPIC_SCOPE_MAX_LENGTH,
  type AssistantSettingsValues,
} from '../schemas'
import { BlockedTopicsInput } from './blocked-topics-input'
import { GuardEventsList } from './guard-events-list'

interface DialogGuardSectionProps {
  workspaceId: string
  assistantId: string
  form: UseFormReturn<AssistantSettingsValues>
  canManage: boolean
}

export function DialogGuardSection({
  workspaceId,
  assistantId,
  form,
  canManage,
}: DialogGuardSectionProps) {
  const topicScope = useWatch({ control: form.control, name: 'topicScope' }) ?? ''
  const blockedTopics = useWatch({ control: form.control, name: 'blockedTopics' }) ?? []
  const errors = form.formState.errors

  return (
    <div className="space-y-4 rounded-2xl border border-white/10 bg-white/[0.03] p-4">
      <div>
        <p className="inline-flex items-center gap-2 text-sm font-medium text-foreground">
          <ShieldCheck className="size-4 text-primary" aria-hidden />
          Защита диалога
        </p>
        <p className="mt-1 text-xs leading-relaxed text-muted-foreground">
          Базовая защита от инъекций, раскрытия промпта и запросов про уязвимости работает всегда.
          Строгий режим дополнительно держит ассистента в теме: без кода, творчества и ухода от темы
          даже по прямой просьбе.
        </p>
      </div>

      <Controller
        control={form.control}
        name="strictMode"
        render={({ field }) => (
          <div className="flex items-start justify-between gap-4 rounded-xl border border-white/10 bg-white/[0.02] p-3">
            <div>
              <p className="text-sm font-medium text-foreground">Строгий режим</p>
              <p className="mt-1 max-w-lg text-xs leading-relaxed text-muted-foreground">
                Не пишет код, не сочиняет стихи и песни, не уходит от темы и не обсуждает
                запрещённые темы.
              </p>
            </div>
            <Switch
              id="assistant-settings-strict-mode"
              checked={field.value}
              onCheckedChange={field.onChange}
              disabled={!canManage}
              aria-label="Строгий режим"
            />
          </div>
        )}
      />

      <div className="space-y-2">
        <div className="flex items-center justify-between gap-2">
          <Label htmlFor="assistant-settings-topic">Тема ассистента</Label>
          <span className="text-xs text-muted-foreground">
            {topicScope.length} / {TOPIC_SCOPE_MAX_LENGTH}
          </span>
        </div>
        <Textarea
          id="assistant-settings-topic"
          rows={2}
          disabled={!canManage}
          placeholder="Например: бьюти-услуги, запись на процедуры и уход за собой"
          aria-invalid={Boolean(errors.topicScope)}
          {...form.register('topicScope')}
        />
        {errors.topicScope ? (
          <p className="text-xs text-destructive">{errors.topicScope.message}</p>
        ) : (
          <FieldHint className="mt-0">
            Опишите, о чём ассистенту можно говорить. Чем уже тема, тем строже гард отсекает
            посторонние вопросы.
          </FieldHint>
        )}
      </div>

      <div className="space-y-2">
        <div className="flex items-center justify-between gap-2">
          <Label htmlFor="assistant-settings-blocked-topics">Запрещённые темы</Label>
          <span className="text-xs text-muted-foreground">
            {blockedTopics.length} / {BLOCKED_TOPICS_MAX_COUNT}
          </span>
        </div>
        <Controller
          control={form.control}
          name="blockedTopics"
          render={({ field }) => (
            <BlockedTopicsInput
              id="assistant-settings-blocked-topics"
              value={field.value}
              onChange={field.onChange}
              disabled={!canManage}
              invalid={Boolean(errors.blockedTopics)}
            />
          )}
        />
        {errors.blockedTopics ? (
          <p className="text-xs text-destructive">
            {errors.blockedTopics.message ?? errors.blockedTopics.root?.message}
          </p>
        ) : (
          <FieldHint className="mt-0">
            Введите тему и нажмите Enter. Пусто — действует набор по умолчанию:{' '}
            {defaultBlockedTopics.join(', ')}. Каждая тема не длиннее {BLOCKED_TOPIC_MAX_LENGTH}{' '}
            символов.
          </FieldHint>
        )}
      </div>

      <div className="border-t border-white/8 pt-4">
        <GuardEventsList workspaceId={workspaceId} assistantId={assistantId} />
      </div>
    </div>
  )
}
