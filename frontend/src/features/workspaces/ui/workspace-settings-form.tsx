import { zodResolver } from '@hookform/resolvers/zod'
import { KeyRound, Loader2, Save } from 'lucide-react'
import { useForm } from 'react-hook-form'
import { toast } from 'sonner'

import type { WorkspaceDetails } from '@/entities/workspace'
import { getErrorMessage } from '@/shared/api/errors'
import { Badge } from '@/shared/ui/badge'
import { Button } from '@/shared/ui/button'
import { FieldHint } from '@/shared/ui/field-hint'
import { Input } from '@/shared/ui/input'
import { Label } from '@/shared/ui/label'

import { useUpdateWorkspace } from '../hooks'
import { workspaceSettingsSchema, type WorkspaceSettingsValues } from '../schemas'

interface WorkspaceSettingsFormProps {
  workspace: WorkspaceDetails
  canManage: boolean
}

export function WorkspaceSettingsForm({ workspace, canManage }: WorkspaceSettingsFormProps) {
  const updateWorkspace = useUpdateWorkspace(workspace.id)
  const form = useForm<WorkspaceSettingsValues>({
    resolver: zodResolver(workspaceSettingsSchema),
    values: { name: workspace.name, llmApiKey: '' },
  })

  const onSubmit = form.handleSubmit(async (values) => {
    try {
      await updateWorkspace.mutateAsync({
        name: values.name,
        llmApiKey: values.llmApiKey?.trim() || undefined,
      })
      form.resetField('llmApiKey', { defaultValue: '' })
      toast.success('Настройки проекта сохранены')
    } catch (error) {
      toast.error('Не удалось сохранить настройки', {
        description: getErrorMessage(error),
      })
    }
  })

  return (
    <form onSubmit={onSubmit} className="space-y-6" noValidate>
      <div className="space-y-2">
        <Label htmlFor="settings-name">Название проекта</Label>
        <Input
          id="settings-name"
          disabled={!canManage}
          aria-invalid={Boolean(form.formState.errors.name)}
          {...form.register('name')}
        />
        {form.formState.errors.name ? (
          <p className="text-xs text-destructive">{form.formState.errors.name.message}</p>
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
        {form.formState.errors.llmApiKey ? (
          <p className="text-xs text-destructive">{form.formState.errors.llmApiKey.message}</p>
        ) : (
          <FieldHint className="mt-0">
            {workspace.llmApiKeyMasked
              ? 'Ключ хранится в зашифрованном виде и показывается только в маске. Оставьте поле пустым, чтобы не менять.'
              : 'Без собственного ключа ассистенты используют общий ключ платформы. Ключ хранится в зашифрованном виде.'}
          </FieldHint>
        )}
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
    </form>
  )
}
