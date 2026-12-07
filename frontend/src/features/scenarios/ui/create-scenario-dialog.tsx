import { zodResolver } from '@hookform/resolvers/zod'
import { Loader2, Workflow } from 'lucide-react'
import { useState } from 'react'
import { useForm } from 'react-hook-form'
import { useNavigate } from 'react-router-dom'
import { toast } from 'sonner'

import { normalizeScenarioTriggers } from '@/entities/scenario'
import { getErrorMessage } from '@/shared/api/errors'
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

import { useCreateScenario } from '../hooks'
import { scenarioNameSchema, type ScenarioNameValues } from '../schemas'
import { TriggerPhrasesField } from './trigger-phrases-field'

interface CreateScenarioDialogProps {
  workspaceId: string
  open: boolean
  onOpenChange: (open: boolean) => void
}

export function CreateScenarioDialog({
  workspaceId,
  open,
  onOpenChange,
}: CreateScenarioDialogProps) {
  const navigate = useNavigate()
  const createScenario = useCreateScenario(workspaceId)
  const [triggers, setTriggers] = useState<string[]>([])
  const form = useForm<ScenarioNameValues>({
    resolver: zodResolver(scenarioNameSchema),
    defaultValues: { name: '' },
  })

  const nameError = form.formState.errors.name?.message

  const handleOpenChange = (nextOpen: boolean) => {
    if (!nextOpen) {
      form.reset()
      setTriggers([])
    }
    onOpenChange(nextOpen)
  }

  const onSubmit = form.handleSubmit(async (values) => {
    try {
      const scenario = await createScenario.mutateAsync({
        name: values.name,
        triggers: normalizeScenarioTriggers(triggers),
      })
      toast.success('Сценарий создан', { description: scenario.name })
      form.reset()
      setTriggers([])
      onOpenChange(false)
      navigate(`/workspaces/${workspaceId}/scenarios/${scenario.id}`)
    } catch (error) {
      toast.error('Не удалось создать сценарий', { description: getErrorMessage(error) })
    }
  })

  return (
    <Dialog open={open} onOpenChange={handleOpenChange}>
      <DialogContent className="glass-panel gap-5 border-white/12 sm:max-w-md">
        <DialogHeader className="gap-2">
          <span className="flex size-11 items-center justify-center rounded-2xl border border-white/12 bg-primary/15 text-primary">
            <Workflow className="size-5" aria-hidden />
          </span>
          <DialogTitle className="text-lg">Новый сценарий</DialogTitle>
          <DialogDescription>
            Сценарий ответов проекта: стартовая нода, ветки по кнопкам и действия. Активировать его
            у бота можно после публикации.
          </DialogDescription>
        </DialogHeader>

        <form onSubmit={onSubmit} className="space-y-4" noValidate>
          <div className="space-y-2">
            <Label htmlFor="scenario-name">Название сценария</Label>
            <Input
              id="scenario-name"
              placeholder="Например, Приветствие и запись на сервис"
              autoComplete="off"
              autoFocus
              aria-invalid={Boolean(nameError)}
              aria-describedby={nameError ? 'scenario-name-error' : 'scenario-name-hint'}
              {...form.register('name')}
            />
            {nameError ? (
              <p id="scenario-name-error" className="text-xs text-destructive">
                {nameError}
              </p>
            ) : (
              <FieldHint className="mt-0">
                Название видно операторам в библиотеке сценариев проекта.
              </FieldHint>
            )}
          </div>

          <TriggerPhrasesField
            triggers={triggers}
            canEdit
            onAdd={(next) => {
              setTriggers(next)
              return true
            }}
            onRemove={(next) => {
              setTriggers(next)
              return true
            }}
            hint="Необязательно. По этим словам бот запускает сценарий сразу, без обращения к модели. Можно добавить позже."
          />

          <DialogFooter className="gap-2">
            <Button
              type="button"
              variant="ghost"
              onClick={() => handleOpenChange(false)}
              disabled={createScenario.isPending}
            >
              Отмена
            </Button>
            <Button type="submit" disabled={createScenario.isPending}>
              {createScenario.isPending ? <Loader2 className="animate-spin" /> : null}
              Создать сценарий
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}
