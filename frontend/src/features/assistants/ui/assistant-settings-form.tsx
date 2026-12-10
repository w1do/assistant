import { zodResolver } from '@hookform/resolvers/zod'
import { Loader2, Save, Sparkles } from 'lucide-react'
import { Controller, useForm, useWatch } from 'react-hook-form'
import { toast } from 'sonner'

import {
  assistantLanguageLabels,
  assistantToneLabels,
  type Assistant,
  type AssistantLanguage,
  type AssistantTone,
} from '@/entities/assistant'
import { getErrorMessage } from '@/shared/api/errors'
import { Button } from '@/shared/ui/button'
import { FieldHint } from '@/shared/ui/field-hint'
import { Input } from '@/shared/ui/input'
import { Label } from '@/shared/ui/label'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/shared/ui/select'
import { Textarea } from '@/shared/ui/textarea'

import { useUpdateAssistant } from '../hooks'
import {
  assistantPromptPresets,
  assistantSettingsSchema,
  SYSTEM_PROMPT_MAX_LENGTH,
  type AssistantSettingsValues,
} from '../schemas'
import { AdminIdsInput, AdminIdsStatus } from './admin-ids-input'
import { BotTokenField } from './bot-token-field'
import { DialogGuardSection } from './dialog-guard-section'

const TONES: AssistantTone[] = ['friendly', 'formal', 'neutral', 'playful']
const LANGUAGES: AssistantLanguage[] = ['ru', 'en', 'auto']

interface AssistantSettingsFormProps {
  workspaceId: string
  assistant: Assistant
  canManage: boolean
}

export function AssistantSettingsForm({
  workspaceId,
  assistant,
  canManage,
}: AssistantSettingsFormProps) {
  const updateAssistant = useUpdateAssistant(workspaceId, assistant.id)
  const form = useForm<AssistantSettingsValues>({
    resolver: zodResolver(assistantSettingsSchema),
    values: {
      name: assistant.name,
      botToken: '',
      adminIds: assistant.adminIds,
      systemPrompt: assistant.systemPrompt,
      tone: assistant.tone,
      language: assistant.language,
      strictMode: assistant.strictMode,
      topicScope: assistant.topicScope ?? '',
      blockedTopics: assistant.blockedTopics,
    },
  })
  const adminIds = useWatch({ control: form.control, name: 'adminIds' }) ?? []
  const systemPrompt = useWatch({ control: form.control, name: 'systemPrompt' }) ?? ''

  const onSubmit = form.handleSubmit(async (values) => {
    try {
      await updateAssistant.mutateAsync({
        name: values.name,
        adminIds: values.adminIds,
        systemPrompt: values.systemPrompt,
        tone: values.tone,
        language: values.language,
        strictMode: values.strictMode,
        topicScope: values.topicScope ? values.topicScope : null,
        blockedTopics: values.blockedTopics,
        ...(values.botToken.trim() ? { botToken: values.botToken.trim() } : {}),
      })
      form.resetField('botToken', { defaultValue: '' })
      toast.success('Настройки ассистента сохранены')
    } catch (error) {
      toast.error('Не удалось сохранить настройки', { description: getErrorMessage(error) })
    }
  })

  return (
    <form onSubmit={onSubmit} className="space-y-6" noValidate>
      <div className="space-y-2">
        <Label htmlFor="assistant-settings-name">Название</Label>
        <Input
          id="assistant-settings-name"
          disabled={!canManage}
          aria-invalid={Boolean(form.formState.errors.name)}
          {...form.register('name')}
        />
        {form.formState.errors.name ? (
          <p className="text-xs text-destructive">{form.formState.errors.name.message}</p>
        ) : (
          <FieldHint className="mt-0">
            Имя видно в панели; в Telegram бот называется иначе.
          </FieldHint>
        )}
      </div>

      <div className="space-y-2">
        <Label htmlFor="assistant-settings-token">Токен бота</Label>
        <Controller
          control={form.control}
          name="botToken"
          render={({ field }) => (
            <BotTokenField
              id="assistant-settings-token"
              workspaceId={workspaceId}
              assistantId={assistant.id}
              value={field.value}
              onChange={field.onChange}
              disabled={!canManage}
              invalid={Boolean(form.formState.errors.botToken)}
              maskedToken={assistant.botTokenMasked}
            />
          )}
        />
        {form.formState.errors.botToken ? (
          <p className="text-xs text-destructive">{form.formState.errors.botToken.message}</p>
        ) : (
          <FieldHint className="mt-0">
            Новый токен заменит текущий. Значение хранится в зашифрованном виде и показывается
            только в маске.
          </FieldHint>
        )}
      </div>

      <div className="space-y-2">
        <Label htmlFor="assistant-settings-admins">ID администраторов</Label>
        <Controller
          control={form.control}
          name="adminIds"
          render={({ field }) => (
            <AdminIdsInput
              id="assistant-settings-admins"
              value={field.value}
              onChange={field.onChange}
              disabled={!canManage}
              invalid={Boolean(form.formState.errors.adminIds)}
            />
          )}
        />
        {form.formState.errors.adminIds ? (
          <p className="text-xs text-destructive">
            {form.formState.errors.adminIds.message ?? form.formState.errors.adminIds.root?.message}
          </p>
        ) : (
          <AdminIdsStatus hasIds={adminIds.length > 0} />
        )}
        <FieldHint className="mt-0">
          Узнать свой ID можно у @userinfobot. На эти аккаунты приходят уведомления об эскалации.
        </FieldHint>
      </div>

      <div className="space-y-2">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <Label htmlFor="assistant-settings-prompt">Системный промпт</Label>
          <span className="text-xs text-muted-foreground">
            {systemPrompt.length} / {SYSTEM_PROMPT_MAX_LENGTH}
          </span>
        </div>
        <Textarea
          id="assistant-settings-prompt"
          rows={5}
          disabled={!canManage}
          placeholder="Опишите роль, стиль и границы ответов ассистента"
          aria-invalid={Boolean(form.formState.errors.systemPrompt)}
          {...form.register('systemPrompt')}
        />
        {form.formState.errors.systemPrompt ? (
          <p className="text-xs text-destructive">{form.formState.errors.systemPrompt.message}</p>
        ) : (
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="inline-flex items-center gap-1 text-xs text-muted-foreground">
              <Sparkles className="size-3" aria-hidden />
              Шаблоны:
            </span>
            {assistantPromptPresets.map((preset) => (
              <Button
                key={preset.id}
                type="button"
                variant="outline"
                size="sm"
                className="h-6 rounded-full px-2 text-[11px]"
                disabled={!canManage}
                onClick={() => form.setValue('systemPrompt', preset.prompt, { shouldDirty: true })}
              >
                {preset.label}
              </Button>
            ))}
          </div>
        )}
      </div>

      <DialogGuardSection
        workspaceId={workspaceId}
        assistantId={assistant.id}
        form={form}
        canManage={canManage}
      />

      <div className="grid gap-4 sm:grid-cols-2">
        <div className="space-y-2">
          <Label htmlFor="assistant-settings-tone">Тон общения</Label>
          <Controller
            control={form.control}
            name="tone"
            render={({ field }) => (
              <Select value={field.value} onValueChange={field.onChange} disabled={!canManage}>
                <SelectTrigger id="assistant-settings-tone" className="w-full">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {TONES.map((tone) => (
                    <SelectItem key={tone} value={tone}>
                      {assistantToneLabels[tone]}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            )}
          />
          <FieldHint className="mt-0">
            Дружелюбный, официальный, нейтральный или игривый стиль ответов.
          </FieldHint>
        </div>

        <div className="space-y-2">
          <Label htmlFor="assistant-settings-language">Язык ответов</Label>
          <Controller
            control={form.control}
            name="language"
            render={({ field }) => (
              <Select value={field.value} onValueChange={field.onChange} disabled={!canManage}>
                <SelectTrigger id="assistant-settings-language" className="w-full">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {LANGUAGES.map((language) => (
                    <SelectItem key={language} value={language}>
                      {assistantLanguageLabels[language]}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            )}
          />
          <FieldHint className="mt-0">
            Автоопределение подстраивается под язык пользователя.
          </FieldHint>
        </div>
      </div>

      {!canManage ? (
        <FieldHint tone="error" className="mt-0">
          Ваша роль — «Редактор»: настройки доступны только для чтения.
        </FieldHint>
      ) : null}

      <div className="flex items-center gap-3 border-t border-white/8 pt-5">
        <Button type="submit" disabled={!canManage || updateAssistant.isPending}>
          {updateAssistant.isPending ? <Loader2 className="animate-spin" /> : <Save />}
          Сохранить изменения
        </Button>
        {form.formState.isDirty ? (
          <span className="text-xs text-muted-foreground">Есть несохранённые изменения</span>
        ) : null}
      </div>
    </form>
  )
}
