import { Loader2, Trash2, TriangleAlert } from 'lucide-react'
import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { toast } from 'sonner'

import type { WorkspaceDetails } from '@/entities/workspace'
import { getErrorMessage } from '@/shared/api/errors'
import { Button } from '@/shared/ui/button'
import { ConfirmDialog } from '@/shared/ui/confirm-dialog'
import { FieldHint } from '@/shared/ui/field-hint'

import { useDeleteWorkspace } from '../hooks'

export function WorkspaceDangerZone({ workspace }: { workspace: WorkspaceDetails }) {
  const navigate = useNavigate()
  const deleteWorkspace = useDeleteWorkspace(workspace.id)
  const [confirmOpen, setConfirmOpen] = useState(false)

  if (workspace.role !== 'owner') {
    return null
  }

  const handleDelete = async () => {
    try {
      await deleteWorkspace.mutateAsync()
      toast.success('Проект удалён', { description: workspace.name })
      navigate('/workspaces')
    } catch (error) {
      toast.error('Не удалось удалить проект', { description: getErrorMessage(error) })
    }
  }

  return (
    <>
      <div className="flex flex-col gap-3 rounded-2xl border border-destructive/30 bg-destructive/[0.06] p-4 sm:flex-row sm:items-center sm:justify-between">
        <div className="flex items-start gap-3">
          <span className="flex size-9 shrink-0 items-center justify-center rounded-xl border border-destructive/30 bg-destructive/10 text-destructive">
            <TriangleAlert className="size-4" aria-hidden />
          </span>
          <div>
            <p className="text-sm font-medium text-foreground">Удалить проект</p>
            <FieldHint className="mt-1">
              Будут удалены ассистенты, база знаний, пользователи бота и приглашения. Действие
              необратимо.
            </FieldHint>
          </div>
        </div>

        <Button
          type="button"
          variant="destructive"
          className="shrink-0"
          onClick={() => setConfirmOpen(true)}
          disabled={deleteWorkspace.isPending}
        >
          {deleteWorkspace.isPending ? <Loader2 className="animate-spin" /> : <Trash2 />}
          Удалить проект
        </Button>
      </div>

      <ConfirmDialog
        open={confirmOpen}
        onOpenChange={setConfirmOpen}
        title="Удалить проект навсегда?"
        description={
          <>
            Все данные проекта <span className="font-medium text-foreground">{workspace.name}</span>{' '}
            — ассистенты, документы, пользователи бота и приглашения — будут удалены. Отменить это
            действие нельзя.
          </>
        }
        confirmLabel="Удалить проект"
        destructive
        requireText={workspace.name}
        requireTextLabel={`Введите название «${workspace.name}», чтобы подтвердить`}
        pending={deleteWorkspace.isPending}
        onConfirm={() => void handleDelete()}
      />
    </>
  )
}
