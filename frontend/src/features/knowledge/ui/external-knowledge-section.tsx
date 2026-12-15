import { zodResolver } from '@hookform/resolvers/zod'
import { CircleAlert, CircleCheck, Globe, Loader2, PlugZap, RefreshCw, Save } from 'lucide-react'
import { useMemo, useState } from 'react'
import { Controller, useForm, useWatch } from 'react-hook-form'
import { toast } from 'sonner'

import { getErrorMessage } from '@/shared/api/errors'
import { cn } from '@/shared/lib/cn'
import { Button } from '@/shared/ui/button'
import { Checkbox } from '@/shared/ui/checkbox'
import { EmptyState } from '@/shared/ui/empty-state'
import { FieldHint } from '@/shared/ui/field-hint'
import { Input } from '@/shared/ui/input'
import { Label } from '@/shared/ui/label'
import { Skeleton } from '@/shared/ui/skeleton'
import { Switch } from '@/shared/ui/switch'

import {
  useCheckExternalKnowledge,
  useExternalKnowledgeSettings,
  useUpdateExternalKnowledge,
} from '../hooks'
import { createExternalKnowledgeSchema, type ExternalKnowledgeValues } from '../schemas'
import type {
  ExternalKnowledgeCheckResult,
  ExternalKnowledgeCheckStatus,
  ExternalKnowledgeSettings,
  ExternalKnowledgeUpdatePayload,
} from '../types'

const CHECK_STATUS_LABELS: Record<ExternalKnowledgeCheckStatus, string> = {
  ok: 'Подключение работает',
  unauthorized: 'Внешняя база отклонила API-ключ',
  not_found: 'Проект не найден во внешней базе знаний',
  invalid_url: 'Некорректная ссылка API',
  unavailable: 'Внешняя база знаний недоступна',
  timeout: 'Превышено время ожидания ответа',
  not_configured: 'Подключение не настроено',
  error: 'Ошибка проверки подключения',
}

function toFormValues(settings: ExternalKnowledgeSettings): ExternalKnowledgeValues {
  return {
    enabled: settings.enabled,
    url: settings.url ?? '',
    projectId: settings.projectId ?? '',
    apiKey: '',
    clearApiKey: false,
  }
}

interface ExternalKnowledgeSectionProps {
  workspaceId: string
  assistantId: string
  canManage: boolean
}

export function ExternalKnowledgeSection({
  workspaceId,
  assistantId,
  canManage,
}: ExternalKnowledgeSectionProps) {
  const settingsQuery = useExternalKnowledgeSettings(workspaceId, assistantId)

  return (
    <section
      aria-labelledby="external-knowledge-title"
      className="space-y-4 rounded-2xl border border-white/10 bg-white/[0.02] p-4 sm:p-5"
    >
      <div className="flex items-start gap-3">
        <span className="flex size-9 shrink-0 items-center justify-center rounded-xl border border-white/10 bg-white/[0.04] text-primary">
          <Globe className="size-4" aria-hidden />
        </span>
        <div>
          <h3 id="external-knowledge-title" className="text-sm font-semibold text-foreground">
            Внешняя база знаний
          </h3>
          <p className="mt-1 text-xs leading-relaxed text-muted-foreground">
            Ассистент дополнительно ищет ответы во внешней базе знаний проекта по API. Документы
            выше продолжают работать вместе с ней.
          </p>
        </div>
      </div>

      {settingsQuery.isPending ? (
        <div className="space-y-3" aria-busy="true">
          <Skeleton className="h-14 rounded-2xl" />
          <Skeleton className="h-28 rounded-2xl" />
        </div>
      ) : settingsQuery.isError ? (
        <EmptyState
          compact
          icon={Globe}
          title="Не удалось загрузить настройки внешней базы знаний"
          description={getErrorMessage(
            settingsQuery.error,
            'Проверьте подключение и попробуйте ещё раз.',
          )}
          action={
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => void settingsQuery.refetch()}
              disabled={settingsQuery.isFetching}
            >
              <RefreshCw className={settingsQuery.isFetching ? 'animate-spin' : undefined} />
              Повторить
            </Button>
          }
        />
      ) : (
        <ExternalKnowledgeForm
          workspaceId={workspaceId}
          assistantId={assistantId}
          settings={settingsQuery.data}
          canManage={canManage}
        />
      )}
    </section>
  )
}

interface ExternalKnowledgeFormProps {
  workspaceId: string
  assistantId: string
  settings: ExternalKnowledgeSettings
  canManage: boolean
}

function ExternalKnowledgeForm({
  workspaceId,
  assistantId,
  settings,
  canManage,
}: ExternalKnowledgeFormProps) {
  const updateMutation = useUpdateExternalKnowledge(workspaceId, assistantId)
  const checkMutation = useCheckExternalKnowledge(workspaceId, assistantId)
  const [checkResult, setCheckResult] = useState<ExternalKnowledgeCheckResult | null>(null)
  const resolver = useMemo(
    () => zodResolver(createExternalKnowledgeSchema(Boolean(settings.apiKeyMasked))),
    [settings.apiKeyMasked],
  )
  const form = useForm<ExternalKnowledgeValues>({
    resolver,
    values: toFormValues(settings),
  })
  const clearApiKey = useWatch({ control: form.control, name: 'clearApiKey' }) ?? false
  const savedKeyMasked = settings.apiKeyMasked

  const onSubmit = form.handleSubmit(async (values) => {
    const url = values.url.trim()
    const projectId = values.projectId.trim()
    const apiKey = values.apiKey.trim()
    const payload: ExternalKnowledgeUpdatePayload = {
      enabled: values.enabled,
      url: url || null,
      project_id: projectId || null,
    }

    if (values.clearApiKey) {
      payload.clear_api_key = true
    } else if (apiKey) {
      payload.api_key = apiKey
    }

    try {
      const updated = await updateMutation.mutateAsync(payload)
      form.reset(toFormValues(updated))
      setCheckResult(null)
      toast.success('Настройки внешней базы знаний сохранены')
    } catch (error) {
      toast.error('Не удалось сохранить настройки внешней базы знаний', {
        description: getErrorMessage(error),
      })
    }
  })

  const handleCheck = async () => {
    const values = form.getValues()
    const url = values.url.trim()
    const projectId = values.projectId.trim()
    const apiKey = values.apiKey.trim()

    try {
      const result = await checkMutation.mutateAsync({
        url: url || null,
        project_id: projectId || null,
        ...(apiKey ? { api_key: apiKey } : {}),
      })
      setCheckResult(result)
    } catch (error) {
      setCheckResult({
        ok: false,
        status: 'error',
        message: getErrorMessage(error, 'Не удалось проверить подключение'),
      })
    }
  }

  return (
    <form onSubmit={onSubmit} className="space-y-4" noValidate>
      <Controller
        control={form.control}
        name="enabled"
        render={({ field }) => (
          <div className="flex items-center justify-between gap-3 rounded-2xl border border-white/10 bg-white/[0.03] px-4 py-3">
            <div>
              <Label htmlFor="external-knowledge-enabled">Включить внешнюю базу знаний</Label>
              <p className="mt-1 text-xs leading-relaxed text-muted-foreground">
                Поиск по внешней базе идёт вместе с поиском по загруженным документам.
              </p>
            </div>
            <Switch
              id="external-knowledge-enabled"
              checked={field.value}
              onCheckedChange={field.onChange}
              disabled={!canManage}
            />
          </div>
        )}
      />

      <div className="space-y-2">
        <Label htmlFor="external-knowledge-url">Ссылка API</Label>
        <Input
          id="external-knowledge-url"
          placeholder="https://rag.w1do.ru/api/v1"
          disabled={!canManage}
          aria-invalid={Boolean(form.formState.errors.url)}
          {...form.register('url')}
        />
        {form.formState.errors.url ? (
          <p className="text-xs text-destructive">{form.formState.errors.url.message}</p>
        ) : (
          <FieldHint className="mt-0">
            Адрес API внешней базы знаний, например https://rag.w1do.ru/api/v1.
          </FieldHint>
        )}
      </div>

      <div className="space-y-2">
        <Label htmlFor="external-knowledge-project">Проект (project_id)</Label>
        <Input
          id="external-knowledge-project"
          disabled={!canManage}
          aria-invalid={Boolean(form.formState.errors.projectId)}
          {...form.register('projectId')}
        />
        {form.formState.errors.projectId ? (
          <p className="text-xs text-destructive">{form.formState.errors.projectId.message}</p>
        ) : (
          <FieldHint className="mt-0">Идентификатор проекта во внешней базе знаний.</FieldHint>
        )}
      </div>

      <div className="space-y-2">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <Label htmlFor="external-knowledge-api-key">API-ключ</Label>
          <span className="text-xs text-muted-foreground">
            {savedKeyMasked ? `Сохранён: ${savedKeyMasked}` : 'Ключ не сохранён'}
          </span>
        </div>
        <Input
          id="external-knowledge-api-key"
          type="password"
          autoComplete="off"
          placeholder={savedKeyMasked ? 'Оставьте пустым, чтобы не менять' : 'Введите API-ключ'}
          disabled={!canManage || clearApiKey}
          aria-invalid={Boolean(form.formState.errors.apiKey)}
          {...form.register('apiKey')}
        />
        {form.formState.errors.apiKey ? (
          <p className="text-xs text-destructive">{form.formState.errors.apiKey.message}</p>
        ) : (
          <FieldHint className="mt-0">
            {savedKeyMasked
              ? `Сохранённый ключ: ${savedKeyMasked}. Оставьте поле пустым, чтобы не менять.`
              : 'Ключ передаётся только при сохранении и показывается в маске.'}
          </FieldHint>
        )}
      </div>

      {savedKeyMasked ? (
        <Controller
          control={form.control}
          name="clearApiKey"
          render={({ field }) => (
            <div className="space-y-2">
              <div className="flex items-center gap-2">
                <Checkbox
                  id="external-knowledge-clear-key"
                  checked={field.value}
                  onCheckedChange={(checked) => {
                    const next = checked === true
                    field.onChange(next)
                    if (next) {
                      form.setValue('apiKey', '', { shouldDirty: true })
                    }
                  }}
                  disabled={!canManage}
                />
                <Label htmlFor="external-knowledge-clear-key">Очистить сохранённый ключ</Label>
              </div>
              {form.formState.errors.clearApiKey ? (
                <p className="text-xs text-destructive">
                  {form.formState.errors.clearApiKey.message}
                </p>
              ) : null}
            </div>
          )}
        />
      ) : null}

      {!canManage ? (
        <FieldHint tone="error" className="mt-0">
          Ваша роль — «Редактор»: менять настройки внешней базы знаний могут владелец и
          администратор. Проверить подключение можно без изменения настроек.
        </FieldHint>
      ) : null}

      {checkResult ? (
        <div
          role={checkResult.ok ? 'status' : 'alert'}
          className={cn(
            'flex items-start gap-2.5 rounded-2xl border px-4 py-3 text-sm',
            checkResult.ok
              ? 'border-success/30 bg-success/10 text-success'
              : 'border-destructive/30 bg-destructive/10 text-destructive',
          )}
        >
          {checkResult.ok ? (
            <CircleCheck className="mt-0.5 size-4 shrink-0" aria-hidden />
          ) : (
            <CircleAlert className="mt-0.5 size-4 shrink-0" aria-hidden />
          )}
          <div className="space-y-0.5">
            <p className="font-medium">
              {checkResult.ok ? 'Подключение работает' : 'Проверка подключения не пройдена'}
            </p>
            <p className="text-xs leading-relaxed">
              {checkResult.message || CHECK_STATUS_LABELS[checkResult.status]}
            </p>
          </div>
        </div>
      ) : null}

      <div className="flex flex-wrap items-center gap-3 border-t border-white/8 pt-4">
        <Button type="submit" disabled={!canManage || updateMutation.isPending}>
          {updateMutation.isPending ? <Loader2 className="animate-spin" /> : <Save />}
          Сохранить
        </Button>
        <Button
          type="button"
          variant="outline"
          disabled={checkMutation.isPending}
          onClick={() => void handleCheck()}
        >
          {checkMutation.isPending ? <Loader2 className="animate-spin" /> : <PlugZap />}
          Проверить подключение
        </Button>
      </div>
    </form>
  )
}
