import { Bot, Plus, RefreshCw, ShieldAlert, TriangleAlert } from 'lucide-react'
import { useState } from 'react'
import { toast } from 'sonner'

import type { Assistant } from '@/entities/assistant'
import { getErrorMessage } from '@/shared/api/errors'
import { Button } from '@/shared/ui/button'
import { ConfirmDialog } from '@/shared/ui/confirm-dialog'
import { EmptyState } from '@/shared/ui/empty-state'
import { FieldHint } from '@/shared/ui/field-hint'

import { useAssistants, useDeleteAssistant } from '@/features/assistants/hooks'
import { AssistantCard, AssistantCardSkeleton } from '@/features/assistants/ui/assistant-card'
import { CreateAssistantWizard } from './create-assistant-wizard'
import { RenameAssistantDialog } from '@/features/assistants/ui/rename-assistant-dialog'

interface AssistantsPanelProps {
  workspaceId: string
  canManage: boolean
}

export function AssistantsPanel({ workspaceId, canManage }: AssistantsPanelProps) {
  const assistantsQuery = useAssistants(workspaceId)
  const deleteAssistant = useDeleteAssistant(workspaceId)
  const [wizardOpen, setWizardOpen] = useState(false)
  const [renameTarget, setRenameTarget] = useState<Assistant | null>(null)
  const [deleteTarget, setDeleteTarget] = useState<Assistant | null>(null)

  const confirmDelete = async () => {
    if (!deleteTarget) return

    try {
      await deleteAssistant.mutateAsync(deleteTarget.id)
      toast.success('Ассистент удалён', { description: deleteTarget.name })
      setDeleteTarget(null)
    } catch (error) {
      toast.error('Не удалось удалить ассистента', { description: getErrorMessage(error) })
    }
  }

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h2 className="flex items-center gap-2 text-lg font-semibold text-foreground">
            <Bot className="size-5 text-primary" aria-hidden />
            Ассистенты
            {assistantsQuery.data ? (
              <span className="text-sm font-normal text-muted-foreground">
                · {assistantsQuery.data.length}
              </span>
            ) : null}
          </h2>
          <p className="mt-1 text-sm text-muted-foreground">
            Telegram-боты проекта с собственной базой знаний и настройками.
          </p>
        </div>

        {canManage ? (
          <Button onClick={() => setWizardOpen(true)}>
            <Plus />
            Создать ассистента
          </Button>
        ) : null}
      </div>

      {!canManage ? (
        <FieldHint className="mt-0">
          Ваша роль — «Редактор»: доступен только просмотр ассистентов и их базы знаний.
        </FieldHint>
      ) : null}

      {assistantsQuery.isPending ? (
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3" aria-busy="true">
          {Array.from({ length: 3 }).map((_, index) => (
            <AssistantCardSkeleton key={index} />
          ))}
        </div>
      ) : assistantsQuery.isError ? (
        <EmptyState
          icon={TriangleAlert}
          title="Не удалось загрузить ассистентов"
          description={getErrorMessage(assistantsQuery.error)}
          action={
            <Button
              variant="outline"
              onClick={() => void assistantsQuery.refetch()}
              disabled={assistantsQuery.isFetching}
            >
              <RefreshCw className={assistantsQuery.isFetching ? 'animate-spin' : undefined} />
              Повторить
            </Button>
          }
        />
      ) : !assistantsQuery.data || assistantsQuery.data.length === 0 ? (
        <EmptyState
          icon={Bot}
          title="Пока нет ассистентов"
          description="Создайте Telegram-бота за несколько шагов: подключите токен, задайте характер и загрузите базу знаний."
          action={
            canManage ? (
              <Button onClick={() => setWizardOpen(true)}>
                <Plus />
                Создать ассистента
              </Button>
            ) : (
              <span className="inline-flex items-center gap-1.5 text-xs text-muted-foreground">
                <ShieldAlert className="size-3.5" aria-hidden />
                Создавать ассистентов могут владелец и администратор
              </span>
            )
          }
        />
      ) : (
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
          {assistantsQuery.data.map((assistant) => (
            <AssistantCard
              key={assistant.id}
              workspaceId={workspaceId}
              assistant={assistant}
              canManage={canManage}
              onRename={setRenameTarget}
              onDelete={setDeleteTarget}
            />
          ))}
        </div>
      )}

      <CreateAssistantWizard
        workspaceId={workspaceId}
        open={wizardOpen}
        onOpenChange={setWizardOpen}
      />

      <RenameAssistantDialog
        workspaceId={workspaceId}
        assistant={renameTarget}
        open={Boolean(renameTarget)}
        onOpenChange={(open) => !open && setRenameTarget(null)}
      />

      <ConfirmDialog
        open={Boolean(deleteTarget)}
        onOpenChange={(open) => !open && setDeleteTarget(null)}
        title="Удалить ассистента?"
        description={
          <>
            Ассистент <span className="font-medium text-foreground">{deleteTarget?.name}</span>, его
            база знаний и настройки будут удалены безвозвратно. Бот перестанет отвечать в Telegram.
          </>
        }
        confirmLabel="Удалить ассистента"
        destructive
        requireText={deleteTarget?.name ?? ''}
        requireTextLabel={`Введите название «${deleteTarget?.name ?? ''}», чтобы подтвердить`}
        pending={deleteAssistant.isPending}
        onConfirm={() => void confirmDelete()}
      />
    </div>
  )
}
