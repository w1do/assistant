import { zodResolver } from '@hookform/resolvers/zod'
import { FolderPlus, Loader2 } from 'lucide-react'
import { useForm } from 'react-hook-form'
import { useNavigate } from 'react-router-dom'
import { toast } from 'sonner'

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

import { useCreateWorkspace } from '../hooks'
import { createWorkspaceSchema, type CreateWorkspaceValues } from '../schemas'

interface CreateWorkspaceDialogProps {
  open: boolean
  onOpenChange: (open: boolean) => void
}

export function CreateWorkspaceDialog({ open, onOpenChange }: CreateWorkspaceDialogProps) {
  const navigate = useNavigate()
  const createWorkspace = useCreateWorkspace()
  const form = useForm<CreateWorkspaceValues>({
    resolver: zodResolver(createWorkspaceSchema),
    defaultValues: { name: '' },
  })

  const nameError = form.formState.errors.name?.message

  const handleOpenChange = (nextOpen: boolean) => {
    if (!nextOpen) {
      form.reset()
    }
    onOpenChange(nextOpen)
  }

  const onSubmit = form.handleSubmit(async (values) => {
    try {
      const workspace = await createWorkspace.mutateAsync(values.name)
      toast.success('Проект создан', { description: workspace.name })
      form.reset()
      onOpenChange(false)
      navigate(`/workspaces/${workspace.id}`)
    } catch (error) {
      toast.error('Не удалось создать проект', {
        description: getErrorMessage(error),
      })
    }
  })

  return (
    <Dialog open={open} onOpenChange={handleOpenChange}>
      <DialogContent className="glass-panel gap-5 border-white/12 sm:max-w-md">
        <DialogHeader className="gap-2">
          <span className="flex size-11 items-center justify-center rounded-2xl border border-white/12 bg-primary/15 text-primary">
            <FolderPlus className="size-5" aria-hidden />
          </span>
          <DialogTitle className="text-lg">Новый проект</DialogTitle>
          <DialogDescription>
            Проект объединяет Telegram-ассистентов, базу знаний и пользователей бота. Название можно
            изменить позже в настройках.
          </DialogDescription>
        </DialogHeader>

        <form onSubmit={onSubmit} className="space-y-4" noValidate>
          <div className="space-y-2">
            <Label htmlFor="workspace-name">Название проекта</Label>
            <Input
              id="workspace-name"
              placeholder="Например, Поддержка клиентов"
              autoComplete="off"
              autoFocus
              aria-invalid={Boolean(nameError)}
              aria-describedby={nameError ? 'workspace-name-error' : 'workspace-name-hint'}
              {...form.register('name')}
            />
            {nameError ? (
              <p id="workspace-name-error" className="text-xs text-destructive">
                {nameError}
              </p>
            ) : (
              <FieldHint className="mt-0">
                Адрес проекта (slug) и роли участников настроятся автоматически.
              </FieldHint>
            )}
          </div>

          <DialogFooter className="gap-2">
            <Button
              type="button"
              variant="ghost"
              onClick={() => handleOpenChange(false)}
              disabled={createWorkspace.isPending}
            >
              Отмена
            </Button>
            <Button type="submit" disabled={createWorkspace.isPending}>
              {createWorkspace.isPending ? <Loader2 className="animate-spin" /> : null}
              Создать проект
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}
