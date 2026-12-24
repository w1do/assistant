import { zodResolver } from '@hookform/resolvers/zod'
import { Bot, KeyRound, Loader2, RefreshCw, Save, TriangleAlert } from 'lucide-react'
import { useState, type ReactNode } from 'react'
import { Controller, useForm, useWatch } from 'react-hook-form'
import { toast } from 'sonner'

import type { WorkspaceDetails } from '@/entities/workspace'
import { getErrorMessage, isApiError } from '@/shared/api/errors'
import { Badge } from '@/shared/ui/badge'
import { Button } from '@/shared/ui/button'
import { ConfirmDialog } from '@/shared/ui/confirm-dialog'
import { FieldHint } from '@/shared/ui/field-hint'
import { Input } from '@/shared/ui/input'
import { Label } from '@/shared/ui/label'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/shared/ui/select'

import { useReindexKnowledge, useUpdateWorkspace } from '../hooks'
import { workspaceSettingsSchema, type WorkspaceSettingsValues } from '../schemas'
import type { UpdateWorkspacePayload } from '../api'

interface WorkspaceSettingsFormProps {
  workspace: WorkspaceDetails
  canManage: boolean
}

function settingsValues(workspace: WorkspaceDetails): WorkspaceSettingsValues {
  return {
    name: workspace.name,
    llmApiKey: '',
    llmChatBaseUrl: workspace.llmChatBaseUrl ?? '',
    llmChatModel: workspace.llmChatModel ?? '',
    llmChatApiKey: '',
    llmEmbeddingProvider: workspace.llmEmbeddingProvider ?? workspace.llmDefaults.embeddingProvider,
    llmEmbeddingBaseUrl: workspace.llmEmbeddingBaseUrl ?? '',
    llmEmbeddingModel: workspace.llmEmbeddingModel ?? '',
    llmEmbeddingApiKey: '',
  }
}

function SettingsField({
  id,
  label,
  error,
  children,
}: {
  id: string
  label: string
  error?: string
  children: ReactNode
}) {
  return (
    <div className="space-y-2">
      <Label htmlFor={id}>{label}</Label>
      {children}
      {error ? <p className="text-xs text-destructive">{error}</p> : null}
    </div>
  )
}

export function WorkspaceSettingsForm({ workspace, canManage }: WorkspaceSettingsFormProps) {
  const updateWorkspace = useUpdateWorkspace(workspace.id)
  const reindexKnowledge = useReindexKnowledge(workspace.id)
  const [reindexConfirmOpen, setReindexConfirmOpen] = useState(false)
  // Ключи вводятся заново: отмечаем поля, которые пользователь менял, чтобы
  // очистка поля после ввода отправила сброс (''), а не «не менять».
  // Отметки привязаны к версии данных проекта: после обновления извне форма
  // сбрасывается и устаревшие отметки не должны отправлять пустые ключи.
  const [keyEdits, setKeyEdits] = useState<{
    version: string
    keys: ReadonlySet<'llmChatApiKey' | 'llmEmbeddingApiKey'>
  }>({ version: workspace.updatedAt, keys: new Set() })
  const editedKeys =
    keyEdits.version === workspace.updatedAt
      ? keyEdits.keys
      : new Set<'llmChatApiKey' | 'llmEmbeddingApiKey'>()
  const form = useForm<WorkspaceSettingsValues>({
    resolver: zodResolver(workspaceSettingsSchema),
    values: settingsValues(workspace),
  })

  const markKeyEdited = (key: 'llmChatApiKey' | 'llmEmbeddingApiKey') => {
    setKeyEdits((prev) => {
      const actual = prev.version === workspace.updatedAt
      if (actual && prev.keys.has(key)) return prev
      const keys = actual ? prev.keys : new Set<'llmChatApiKey' | 'llmEmbeddingApiKey'>()
      return { version: workspace.updatedAt, keys: new Set(keys).add(key) }
    })
  }

  const effectiveEmbeddingProvider =
    workspace.llmEmbeddingProvider ?? workspace.llmDefaults.embeddingProvider
  const embeddingProvider =
    useWatch({ control: form.control, name: 'llmEmbeddingProvider' }) ?? effectiveEmbeddingProvider
  const embeddingBaseUrl = useWatch({ control: form.control, name: 'llmEmbeddingBaseUrl' }) ?? ''
  const embeddingModel = useWatch({ control: form.control, name: 'llmEmbeddingModel' }) ?? ''

  const embeddingChanged =
    embeddingProvider !== effectiveEmbeddingProvider ||
    embeddingBaseUrl.trim() !== (workspace.llmEmbeddingBaseUrl ?? '') ||
    embeddingModel.trim() !== (workspace.llmEmbeddingModel ?? '')

  const onSubmit = form.handleSubmit(async (values) => {
    const dirty = form.formState.dirtyFields
    const payload: UpdateWorkspacePayload = {}
    if (dirty.name) payload.name = values.name
    if (dirty.llmChatBaseUrl) payload.llmChatBaseUrl = values.llmChatBaseUrl
    if (dirty.llmChatModel) payload.llmChatModel = values.llmChatModel
    if (dirty.llmEmbeddingProvider) payload.llmEmbeddingProvider = values.llmEmbeddingProvider
    if (dirty.llmEmbeddingBaseUrl) payload.llmEmbeddingBaseUrl = values.llmEmbeddingBaseUrl
    if (dirty.llmEmbeddingModel) payload.llmEmbeddingModel = values.llmEmbeddingModel
    if (editedKeys.has('llmChatApiKey')) payload.llmChatApiKey = values.llmChatApiKey
    if (editedKeys.has('llmEmbeddingApiKey')) {
      payload.llmEmbeddingApiKey = values.llmEmbeddingApiKey
    }
    if (values.llmApiKey?.trim()) payload.llmApiKey = values.llmApiKey.trim()

    try {
      await updateWorkspace.mutateAsync(payload)
      setKeyEdits({ version: workspace.updatedAt, keys: new Set() })
      form.resetField('llmApiKey', { defaultValue: '' })
      form.resetField('llmChatApiKey', { defaultValue: '' })
      form.resetField('llmEmbeddingApiKey', { defaultValue: '' })
      toast.success('Настройки проекта сохранены')
    } catch (error) {
      toast.error('Не удалось сохранить настройки', {
        description:
          isApiError(error) && error.code === 'validation_failed'
            ? error.message
            : getErrorMessage(error),
      })
    }
  })

  const handleReindex = async () => {
    try {
      const result = await reindexKnowledge.mutateAsync()
      setReindexConfirmOpen(false)
      toast.success(`Поставлено в очередь: ${result.queued}`)
    } catch (error) {
      toast.error('Не удалось запустить переиндексацию', { description: getErrorMessage(error) })
    }
  }

  const errors = form.formState.errors

  return (
    <form onSubmit={onSubmit} className="space-y-6" noValidate>
      <div className="space-y-2">
        <Label htmlFor="settings-name">Название проекта</Label>
        <Input
          id="settings-name"
          disabled={!canManage}
          aria-invalid={Boolean(errors.name)}
          {...form.register('name')}
        />
        {errors.name ? (
          <p className="text-xs text-destructive">{errors.name.message}</p>
        ) : (
          <FieldHint className="mt-0">
            Отображается в списке проектов и в переключателе проектов.
          </FieldHint>
        )}
      </div>

      <div className="space-y-2">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <Label htmlFor="settings-llm-key" className="flex items-center gap-1.5">
            <KeyRound className="size-3.5 text-muted-foreground" aria-hidden />
            Ключ OpenCode Go
          </Label>
          <Badge variant="outline" className="rounded-full border-white/10 bg-white/[0.04]">
            {workspace.llmApiKeyMasked
              ? `Текущий: ${workspace.llmApiKeyMasked}`
              : 'Свой ключ не задан'}
          </Badge>
        </div>
        <Input
          id="settings-llm-key"
          type="password"
          autoComplete="off"
          placeholder={workspace.llmApiKeyMasked ? 'Введите новый ключ, чтобы заменить' : 'sk-...'}
          disabled={!canManage}
          aria-describedby="settings-llm-key-hint"
          {...form.register('llmApiKey')}
        />
        {errors.llmApiKey ? (
          <p className="text-xs text-destructive">{errors.llmApiKey.message}</p>
        ) : (
          <FieldHint className="mt-0">
            {workspace.llmApiKeyMasked
              ? 'Ключ хранится в зашифрованном виде и показывается только в маске. Оставьте поле пустым, чтобы не менять.'
              : 'Без собственного ключа ассистенты используют общий ключ платформы. Ключ хранится в зашифрованном виде.'}
          </FieldHint>
        )}
      </div>

      <div className="space-y-5 border-t border-white/8 pt-5">
        <div>
          <p className="inline-flex items-center gap-2 text-sm font-medium text-foreground">
            <Bot className="size-4 text-primary" aria-hidden />
            Модели ИИ
          </p>
          <p className="mt-1 text-xs leading-relaxed text-muted-foreground">
            Собственные модели ответов и эмбеддингов для ассистентов проекта. Пустые поля — значения
            платформы по умолчанию.
          </p>
        </div>

        {workspace.embeddingReindexRequired ? (
          <div className="flex flex-col gap-3 rounded-2xl border border-warning/25 bg-warning/[0.06] p-4 sm:flex-row sm:items-center sm:justify-between">
            <div className="flex items-start gap-3">
              <TriangleAlert className="mt-0.5 size-4 shrink-0 text-warning" aria-hidden />
              <div>
                <p className="text-sm font-medium text-foreground">
                  Нужна переиндексация базы знаний
                </p>
                <p className="mt-1 text-xs leading-relaxed text-muted-foreground">
                  Модель эмбеддингов изменена — база знаний проиндексирована другой моделью, ответы
                  без неё не используют БЗ. Переиндексируйте.
                </p>
              </div>
            </div>
            {canManage ? (
              <Button
                type="button"
                variant="outline"
                className="shrink-0"
                onClick={() => setReindexConfirmOpen(true)}
                disabled={reindexKnowledge.isPending}
              >
                {reindexKnowledge.isPending ? <Loader2 className="animate-spin" /> : <RefreshCw />}
                Переиндексировать базу знаний
              </Button>
            ) : null}
          </div>
        ) : null}

        <div
          role="group"
          aria-label="Модель ответов"
          className="space-y-4 rounded-2xl border border-white/10 bg-white/[0.03] p-4"
        >
          <p className="text-sm font-medium text-foreground">Модель ответов</p>
          <div className="grid gap-4 sm:grid-cols-2">
            <SettingsField
              id="settings-llm-chat-base-url"
              label="Base URL"
              error={errors.llmChatBaseUrl?.message}
            >
              <Input
                id="settings-llm-chat-base-url"
                placeholder={`По умолчанию: ${workspace.llmDefaults.chatBaseUrl}`}
                disabled={!canManage}
                aria-invalid={Boolean(errors.llmChatBaseUrl)}
                {...form.register('llmChatBaseUrl')}
              />
            </SettingsField>
            <SettingsField
              id="settings-llm-chat-model"
              label="Модель"
              error={errors.llmChatModel?.message}
            >
              <Input
                id="settings-llm-chat-model"
                placeholder={`По умолчанию: ${workspace.llmDefaults.chatModel}`}
                disabled={!canManage}
                aria-invalid={Boolean(errors.llmChatModel)}
                {...form.register('llmChatModel')}
              />
            </SettingsField>
          </div>

          <div className="space-y-2">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <Label htmlFor="settings-llm-chat-key" className="flex items-center gap-1.5">
                <KeyRound className="size-3.5 text-muted-foreground" aria-hidden />
                API-ключ
              </Label>
              <Badge variant="outline" className="rounded-full border-white/10 bg-white/[0.04]">
                {workspace.llmChatApiKeyMasked
                  ? `Текущий: ${workspace.llmChatApiKeyMasked}`
                  : 'Свой ключ не задан'}
              </Badge>
            </div>
            <Input
              id="settings-llm-chat-key"
              type="password"
              autoComplete="off"
              placeholder={
                workspace.llmChatApiKeyMasked ? 'Введите новый ключ, чтобы заменить' : 'sk-...'
              }
              disabled={!canManage}
              aria-invalid={Boolean(errors.llmChatApiKey)}
              {...form.register('llmChatApiKey', {
                onChange: () => markKeyEdited('llmChatApiKey'),
              })}
            />
            {errors.llmChatApiKey ? (
              <p className="text-xs text-destructive">{errors.llmChatApiKey.message}</p>
            ) : null}
          </div>

          <FieldHint className="mt-0">
            Пусто — значения платформы по умолчанию. Свой API-ключ нужен, если указан собственный
            адрес.
          </FieldHint>
        </div>

        <div
          role="group"
          aria-label="Модель эмбеддингов"
          className="space-y-4 rounded-2xl border border-white/10 bg-white/[0.03] p-4"
        >
          <p className="text-sm font-medium text-foreground">Модель эмбеддингов</p>

          <SettingsField
            id="settings-llm-embedding-provider"
            label="Провайдер"
            error={errors.llmEmbeddingProvider?.message}
          >
            <Controller
              control={form.control}
              name="llmEmbeddingProvider"
              render={({ field }) => (
                <Select value={field.value} onValueChange={field.onChange} disabled={!canManage}>
                  <SelectTrigger id="settings-llm-embedding-provider" className="w-full">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="openai">OpenAI-совместимый</SelectItem>
                    <SelectItem value="ollama">Ollama</SelectItem>
                  </SelectContent>
                </Select>
              )}
            />
          </SettingsField>

          <div className="grid gap-4 sm:grid-cols-2">
            <SettingsField
              id="settings-llm-embedding-base-url"
              label="Base URL"
              error={errors.llmEmbeddingBaseUrl?.message}
            >
              <Input
                id="settings-llm-embedding-base-url"
                placeholder={`По умолчанию: ${workspace.llmDefaults.embeddingBaseUrl}`}
                disabled={!canManage}
                aria-invalid={Boolean(errors.llmEmbeddingBaseUrl)}
                {...form.register('llmEmbeddingBaseUrl')}
              />
            </SettingsField>
            <SettingsField
              id="settings-llm-embedding-model"
              label="Модель"
              error={errors.llmEmbeddingModel?.message}
            >
              <Input
                id="settings-llm-embedding-model"
                placeholder={`По умолчанию: ${workspace.llmDefaults.embeddingModel}`}
                disabled={!canManage}
                aria-invalid={Boolean(errors.llmEmbeddingModel)}
                {...form.register('llmEmbeddingModel')}
              />
            </SettingsField>
          </div>

          <div className="space-y-2">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <Label htmlFor="settings-llm-embedding-key" className="flex items-center gap-1.5">
                <KeyRound className="size-3.5 text-muted-foreground" aria-hidden />
                API-ключ
              </Label>
              <Badge variant="outline" className="rounded-full border-white/10 bg-white/[0.04]">
                {workspace.llmEmbeddingApiKeyMasked
                  ? `Текущий: ${workspace.llmEmbeddingApiKeyMasked}`
                  : 'Свой ключ не задан'}
              </Badge>
            </div>
            <Input
              id="settings-llm-embedding-key"
              type="password"
              autoComplete="off"
              placeholder={
                workspace.llmEmbeddingApiKeyMasked
                  ? 'Введите новый ключ, чтобы заменить'
                  : embeddingProvider === 'ollama'
                    ? 'Не требуется'
                    : 'sk-...'
              }
              disabled={!canManage}
              aria-invalid={Boolean(errors.llmEmbeddingApiKey)}
              {...form.register('llmEmbeddingApiKey', {
                onChange: () => markKeyEdited('llmEmbeddingApiKey'),
              })}
            />
            {errors.llmEmbeddingApiKey ? (
              <p className="text-xs text-destructive">{errors.llmEmbeddingApiKey.message}</p>
            ) : (
              <FieldHint className="mt-0">
                {embeddingProvider === 'ollama'
                  ? 'Для Ollama API-ключ не обязателен. Пустое поле — сброс к ключу платформы.'
                  : 'Ключ хранится в зашифрованном виде и показывается только в маске. Пустое поле — сброс к ключу платформы.'}
              </FieldHint>
            )}
          </div>

          {workspace.embeddingIndexDim !== null ? (
            <FieldHint className="mt-0">
              Текущий индекс базы знаний: размерность {workspace.embeddingIndexDim}
              {workspace.embeddingIndexModel ? `, модель ${workspace.embeddingIndexModel}` : ''}.
            </FieldHint>
          ) : null}

          {embeddingChanged ? (
            <FieldHint className="mt-0">
              После сохранения настроек понадобится переиндексация базы знаний.
            </FieldHint>
          ) : null}
        </div>
      </div>

      {!canManage ? (
        <FieldHint tone="error" className="mt-0">
          Ваша роль — «Редактор»: менять настройки проекта могут владелец и администратор.
        </FieldHint>
      ) : null}

      <div className="flex items-center gap-3 border-t border-white/8 pt-5">
        <Button type="submit" disabled={!canManage || updateWorkspace.isPending}>
          {updateWorkspace.isPending ? <Loader2 className="animate-spin" /> : <Save />}
          Сохранить изменения
        </Button>
        {form.formState.isDirty ? (
          <span className="text-xs text-muted-foreground">Есть несохранённые изменения</span>
        ) : null}
      </div>

      <ConfirmDialog
        open={reindexConfirmOpen}
        onOpenChange={setReindexConfirmOpen}
        title="Переиндексировать базу знаний?"
        description="Все документы базы знаний проекта будут поставлены в очередь переиндексации с текущими настройками эмбеддингов."
        confirmLabel="Переиндексировать"
        pending={reindexKnowledge.isPending}
        onConfirm={() => void handleReindex()}
      />
    </form>
  )
}
