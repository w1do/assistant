import { ArrowRight, Plus, RefreshCw, ShieldAlert, TriangleAlert, Workflow } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router-dom'

import { scenarioStatusLabels } from '@/entities/scenario'
import { getErrorMessage } from '@/shared/api/errors'
import { formatDate } from '@/shared/lib/format'
import { Badge } from '@/shared/ui/badge'
import { Button } from '@/shared/ui/button'
import { EmptyState } from '@/shared/ui/empty-state'
import { FieldHint } from '@/shared/ui/field-hint'
import { GlassCard } from '@/shared/ui/glass-card'
import { Skeleton } from '@/shared/ui/skeleton'

import { useScenarios } from '../hooks'
import { CreateScenarioDialog } from './create-scenario-dialog'

interface ScenariosPanelProps {
  workspaceId: string
  canManage: boolean
}

export function ScenariosPanel({ workspaceId, canManage }: ScenariosPanelProps) {
  const scenariosQuery = useScenarios(workspaceId)
  const [createOpen, setCreateOpen] = useState(false)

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
            Сценарии ответов проекта: ноды с текстом, кнопками и действиями. Активированные сценарии
            бот выполняет раньше ответа по базе знаний.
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
            <GlassCard key={scenario.id} className="flex flex-wrap items-center gap-3 p-4">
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
                </div>
                <p className="mt-0.5 text-xs text-muted-foreground">
                  {scenario.status === 'published'
                    ? `Версия ${scenario.currentVersion}`
                    : 'Черновик не участвует в ответах ботов'}{' '}
                  · изменён {formatDate(scenario.updatedAt)}
                </p>
              </div>

              <Button asChild variant="outline" size="sm" className="shrink-0">
                <Link
                  to={`/workspaces/${workspaceId}/scenarios/${scenario.id}`}
                  aria-label={`Открыть холст сценария ${scenario.name}`}
                >
                  Открыть холст
                  <ArrowRight />
                </Link>
              </Button>
            </GlassCard>
          ))}
        </div>
      )}

      <CreateScenarioDialog
        workspaceId={workspaceId}
        open={createOpen}
        onOpenChange={setCreateOpen}
      />
    </div>
  )
}
