import {
  ArrowRight,
  Bot,
  Lock,
  Plus,
  RefreshCw,
  ShieldAlert,
  Trash2,
  TriangleAlert,
  Workflow,
} from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { toast } from 'sonner'

import { scenarioStatusLabels, type Scenario } from '@/entities/scenario'
import { getErrorMessage } from '@/shared/api/errors'
import { formatDate } from '@/shared/lib/format'
import { Badge } from '@/shared/ui/badge'
import { Button } from '@/shared/ui/button'
import { ConfirmDialog } from '@/shared/ui/confirm-dialog'
import { EmptyState } from '@/shared/ui/empty-state'
import { FieldHint } from '@/shared/ui/field-hint'
import { GlassCard } from '@/shared/ui/glass-card'
import { Skeleton } from '@/shared/ui/skeleton'
import { Tooltip, TooltipContent, TooltipTrigger } from '@/shared/ui/tooltip'

import { useDeleteScenario, useScenarios } from '../hooks'
import { getScenarioErrorDescription } from '../lib/scenario-errors'
import { ApplyScenarioDialog } from './apply-scenario-dialog'
import { CreateScenarioDialog } from './create-scenario-dialog'
import { ScenarioGenerationPanel } from './scenario-generation-panel'
import { ScenarioTriggersEditor } from './scenario-triggers-editor'

interface ScenariosPanelProps {
  workspaceId: string
  canManage: boolean
}

export function ScenariosPanel({ workspaceId, canManage }: ScenariosPanelProps) {
  const scenariosQuery = useScenarios(workspaceId)
  const deleteScenario = useDeleteScenario(workspaceId)
  const [createOpen, setCreateOpen] = useState(false)
  const [applyTarget, setApplyTarget] = useState<Scenario | null>(null)
  const [deleteTarget, setDeleteTarget] = useState<Scenario | null>(null)

  const confirmDelete = async () => {
    if (!deleteTarget) {
      return
    }

    try {
      await deleteScenario.mutateAsync(deleteTarget.id)
      toast.success('Сценарий удалён', { description: deleteTarget.name })
      setDeleteTarget(null)
    } catch (error) {
      toast.error('Не удалось удалить сценарий', {
        description: getScenarioErrorDescription(error),
      })
    }
  }

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h2 className="flex items-center gap-2 text-lg font-semibold text-foreground">
            <Workflow className="size-5 text-primary" aria-hidden />
            Конструктор ответов
            {scenariosQuery.data ? (
              <span className="text-sm font-normal text-muted-foreground">
                · {scenariosQuery.data.length}
              </span>
            ) : null}
          </h2>
          <p className="mt-1 text-sm text-muted-foreground">
            Сценарии ответов проекта: ноды с текстом, кнопками и действиями. Опубликованные и
            активированные у бота сценарии выполняются раньше ответа по базе знаний.
          </p>
        </div>

        {canManage ? (
          <Button onClick={() => setCreateOpen(true)}>
            <Plus />
            Создать сценарий
          </Button>
        ) : null}
      </div>

      {!canManage ? (
        <FieldHint className="mt-0">
          Ваша роль — «Редактор»: сценарии доступны только для просмотра.
        </FieldHint>
      ) : null}

      {canManage ? <ScenarioGenerationPanel workspaceId={workspaceId} /> : null}

      {scenariosQuery.isPending ? (
        <div className="grid gap-3" aria-busy="true">
          {Array.from({ length: 2 }).map((_, index) => (
            <div key={index} className="glass-subtle flex items-center gap-3 rounded-2xl p-4">
              <Skeleton className="size-10 rounded-xl" />
              <div className="flex-1 space-y-2">
                <Skeleton className="h-3.5 w-40" />
                <Skeleton className="h-3 w-24" />
              </div>
            </div>
          ))}
        </div>
      ) : scenariosQuery.isError ? (
        <EmptyState
          icon={TriangleAlert}
          title="Не удалось загрузить сценарии"
          description={getErrorMessage(scenariosQuery.error)}
          action={
            <Button
              variant="outline"
              onClick={() => void scenariosQuery.refetch()}
              disabled={scenariosQuery.isFetching}
            >
              <RefreshCw className={scenariosQuery.isFetching ? 'animate-spin' : undefined} />
              Повторить
            </Button>
          }
        />
      ) : !scenariosQuery.data || scenariosQuery.data.length === 0 ? (
        <EmptyState
          icon={Workflow}
          title="Сценариев пока нет"
          description="Сценарий задаёт предсказуемую ветку ответа: приветствие, скидку, запись на сервис. Активируйте его у бота после публикации."
          action={
            canManage ? (
              <Button onClick={() => setCreateOpen(true)}>
                <Plus />
                Создать сценарий
              </Button>
            ) : (
              <span className="inline-flex items-center gap-1.5 text-xs text-muted-foreground">
                <ShieldAlert className="size-3.5" aria-hidden />
                Создавать сценарии могут владелец и администратор
              </span>
            )
          }
        />
      ) : (
        <div className="grid gap-3">
          {scenariosQuery.data.map((scenario) => (
            <GlassCard key={scenario.id} className="space-y-3 p-4">
              <div className="flex flex-wrap items-center gap-3">
                <span className="flex size-10 shrink-0 items-center justify-center rounded-xl border border-white/10 bg-white/[0.04] text-primary">
                  <Workflow className="size-4" aria-hidden />
                </span>

                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <p className="truncate text-sm font-medium text-foreground">{scenario.name}</p>
                    <Badge
                      variant="outline"
                      className={
                        scenario.status === 'published'
                          ? 'rounded-full border-success/35 bg-success/12 text-[11px] text-success'
                          : 'rounded-full border-white/12 bg-white/[0.04] text-[11px] text-muted-foreground'
                      }
                    >
                      {scenarioStatusLabels[scenario.status]}
                    </Badge>
                    {scenario.isReadOnly ? (
                      <Tooltip>
                        <TooltipTrigger asChild>
                          <Badge
                            variant="outline"
                            className="rounded-full border-warning/35 bg-warning/10 text-[11px] text-warning"
                          >
                            <Lock className="size-3" aria-hidden />
                            Только чтение
                          </Badge>
                        </TooltipTrigger>
                        <TooltipContent side="bottom">
                          Лимит тарифа понижен: правка и публикация сценария недоступны
                        </TooltipContent>
                      </Tooltip>
                    ) : null}
                  </div>
                  <p className="mt-0.5 text-xs text-muted-foreground">
                    {scenario.status === 'published'
                      ? `Версия ${scenario.currentVersion}`
                      : 'Черновик не участвует в ответах ботов'}{' '}
                    · изменён {formatDate(scenario.updatedAt)}
                  </p>
                </div>

                <div className="flex shrink-0 flex-wrap items-center gap-2">
                  {canManage && scenario.status === 'draft' ? (
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      aria-label={`Применить сценарий ${scenario.name} к ассистенту`}
                      onClick={() => setApplyTarget(scenario)}
                    >
                      <Bot />
                      Применить к ассистенту
                    </Button>
                  ) : null}
                  <Button asChild variant="outline" size="sm">
                    <Link
                      to={`/workspaces/${workspaceId}/scenarios/${scenario.id}`}
                      aria-label={`Открыть холст сценария ${scenario.name}`}
                    >
                      Открыть холст
                      <ArrowRight />
                    </Link>
                  </Button>
                  {canManage && !scenario.isReadOnly ? (
                    <Button
                      type="button"
                      variant="ghost"
                      size="icon-sm"
                      className="text-muted-foreground hover:text-destructive"
                      disabled={deleteScenario.isPending}
                      onClick={() => setDeleteTarget(scenario)}
                      aria-label={`Удалить сценарий ${scenario.name}`}
                    >
                      <Trash2 className="size-4" aria-hidden />
                    </Button>
                  ) : null}
                </div>
              </div>

              <ScenarioTriggersEditor
                workspaceId={workspaceId}
                scenario={scenario}
                canManage={canManage}
                className="border-t border-white/10 pt-3"
              />
            </GlassCard>
          ))}
        </div>
      )}

      <CreateScenarioDialog
        workspaceId={workspaceId}
        open={createOpen}
        onOpenChange={setCreateOpen}
      />

      {applyTarget ? (
        <ApplyScenarioDialog
          workspaceId={workspaceId}
          scenario={applyTarget}
          open
          onOpenChange={(open) => {
            if (!open) {
              setApplyTarget(null)
            }
          }}
        />
      ) : null}

      <ConfirmDialog
        open={Boolean(deleteTarget)}
        onOpenChange={(open) => !open && setDeleteTarget(null)}
        title="Удалить сценарий?"
        description={
          <>
            Действие необратимо: сценарий{' '}
            <span className="font-medium text-foreground">{deleteTarget?.name}</span>, его версии и
            активации у ботов будут удалены. Восстановить их нельзя.
          </>
        }
        confirmLabel="Удалить сценарий"
        destructive
        pending={deleteScenario.isPending}
        onConfirm={() => void confirmDelete()}
      />
    </div>
  )
}
