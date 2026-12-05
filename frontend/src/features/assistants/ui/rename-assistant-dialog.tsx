import { zodResolver } from '@hookform/resolvers/zod'
import { Loader2 } from 'lucide-react'
import { useForm } from 'react-hook-form'
import { toast } from 'sonner'

import type { Assistant } from '@/entities/assistant'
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

import { useUpdateAssistant } from '../hooks'
import { renameAssistantSchema, type RenameAssistantValues } from '../schemas'

interface RenameAssistantDialogProps {
  workspaceId: string
  assistant: Assistant | null
  open: boolean
  onOpenChange: (open: boolean) => void
}

export function RenameAssistantDialog({
  workspaceId,
  assistant,
  open,
  onOpenChange,
}: RenameAssistantDialogProps) {
  const update = useUpdateAssistant(workspaceId, assistant?.id ?? '')
  const form = useForm<RenameAssistantValues>({
    resolver: zodResolver(renameAssistantSchema),
    values: { name: assistant?.name ?? '' },
  })

  const onSubmit = form.handleSubmit(async (values) => {
    if (!assistant) return

    try {
      await update.mutateAsync({ name: values.name })
      toast.success('Ассистент переименован', { description: values.name })
      onOpenChange(false)
    } catch (error) {
      toast.error('Не удалось переименовать', { description: getErrorMessage(error) })
    }
  })

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="glass-panel gap-5 border-white/12 sm:max-w-md">
        <DialogHeader className="gap-2">
          <DialogTitle>Переименовать ассистента</DialogTitle>
          <DialogDescription>
            Новое имя увидят участники проекта. Адрес и база знаний не изменятся.
          </DialogDescription>
        </DialogHeader>

        <form onSubmit={onSubmit} className="space-y-4" noValidate>
          <div className="space-y-2">
            <Label htmlFor="rename-assistant-name">Название</Label>
            <Input
              id="rename-assistant-name"
              autoFocus
              aria-invalid={Boolean(form.formState.errors.name)}
              {...form.register('name')}
            />
            {form.formState.errors.name ? (
              <p className="text-xs text-destructive">{form.formState.errors.name.message}</p>
            ) : (
              <FieldHint className="mt-0">От 2 до 80 символов.</FieldHint>
            )}
          </div>

          <DialogFooter className="gap-2">
            <Button
              type="button"
              variant="ghost"
              onClick={() => onOpenChange(false)}
              disabled={update.isPending}
            >
              Отмена
            </Button>
            <Button type="submit" disabled={update.isPending}>
              {update.isPending ? <Loader2 className="animate-spin" /> : null}
              Сохранить
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}
