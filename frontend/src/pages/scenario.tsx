import { ArrowLeft, Lock, RefreshCw, TriangleAlert, Workflow } from 'lucide-react'
import { useMemo } from 'react'
import { Link, useParams } from 'react-router-dom'

import { scenarioStatusLabels } from '@/entities/scenario'
import { useWorkspaceModules } from '@/features/modules/hooks'
import { useScenario } from '@/features/scenarios/hooks'
import { ScenarioCanvas } from '@/features/scenarios/ui/scenario-canvas'
import { useWorkspace } from '@/features/workspaces/hooks'
import { collectScenarioNodes, registeredModules, selectModules } from '@/modules'
import { getErrorMessage } from '@/shared/api/errors'
import { formatDateTime } from '@/shared/lib/format'
import { Badge } from '@/shared/ui/badge'
import { Button } from '@/shared/ui/button'
import { EmptyState } from '@/shared/ui/empty-state'
import { Skeleton } from '@/shared/ui/skeleton'

function PageSkeleton() {
  return (
    <div className="space-y-6" aria-busy="true">
      <Skeleton className="h-3 w-32" />
      <div className="flex items-center gap-4">
        <Skeleton className="size-12 rounded-2xl" />
        <div className="space-y-2">
          <Skeleton className="h-7 w-56" />
          <Skeleton className="h-3 w-40" />
        </div>
      </div>
      <Skeleton className="h-12 w-full rounded-2xl" />
      <Skeleton className="h-[60vh] rounded-3xl" />
    </div>
  )
}

export function ScenarioPage() {
  const { workspaceId, scenarioId } = useParams<{
    workspaceId: string
    scenarioId: string
  }>()

  const workspaceQuery = useWorkspace(workspaceId)
  const scenarioQuery = useScenario(workspaceId, scenarioId)
  const modulesQuery = useWorkspaceModules(workspaceId)

  /**
   * Ноды модулей берутся из установленных на проект: сценарий принадлежит проекту,
   * а не ассистенту, поэтому сохранённая нода должна рисоваться в любом случае.
   */
  const moduleNodes = useMemo(() => {
    const installedKeys = (modulesQuery.data ?? [])
      .filter((module) => module.installed?.status === 'installed')
      .map((module) => module.key)

    return collectScenarioNodes(selectModules(registeredModules, installedKeys))
  }, [modulesQuery.data])

  if (!workspaceId || !scenarioId) {
    return (
      <EmptyState
        icon={TriangleAlert}
        title="Сценарий не найден"
        description="В адресе отсутствует идентификатор проекта или сценария."
        action={
          <Button asChild variant="outline">
            <Link to="/workspaces">Все проекты</Link>
          </Button>
        }
      />
    )
  }

  if (workspaceQuery.isPending || scenarioQuery.isPending) {
    return <PageSkeleton />
  }

  if (scenarioQuery.isError || !scenarioQuery.data) {
    return (
      <EmptyState
        icon={TriangleAlert}
        title="Не удалось открыть сценарий"
        description={getErrorMessage(
          scenarioQuery.error,
          'Сценарий не найден или у вашей учётной записи нет доступа.',
        )}
        action={
          <div className="flex flex-wrap justify-center gap-3">
            <Button
              variant="outline"
              onClick={() => void scenarioQuery.refetch()}
              disabled={scenarioQuery.isFetching}
            >
              <RefreshCw className={scenarioQuery.isFetching ? 'animate-spin' : undefined} />
              Повторить
            </Button>
            <Button asChild variant="ghost">
              <Link to={`/workspaces/${workspaceId}?tab=scenarios`}>К сценариям</Link>
            </Button>
          </div>
        }
      />
    )
  }

  const scenario = scenarioQuery.data
  const canManage = workspaceQuery.data ? workspaceQuery.data.role !== 'editor' : false

  return (
    <div className="flex flex-col gap-3 lg:min-h-0 lg:flex-1">
      <div className="shrink-0">
        <Link
          to={`/workspaces/${workspaceId}?tab=scenarios`}
          className="inline-flex items-center gap-1.5 text-xs text-muted-foreground transition-colors hover:text-foreground"
        >
          <ArrowLeft className="size-3.5" aria-hidden />
          Сценарии проекта
        </Link>

        <div className="mt-2 flex items-center gap-3">
          <span className="flex size-10 items-center justify-center rounded-xl border border-white/12 bg-linear-to-br from-primary/35 to-sky-400/15 text-primary">
            <Workflow className="size-5" aria-hidden />
          </span>

          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2.5">
              <h1 className="truncate text-xl font-semibold tracking-tight text-foreground">
                {scenario.name}
              </h1>
              <Badge
                variant="outline"
                className={
                  scenario.status === 'published'
                    ? 'rounded-full border-success/35 bg-success/12 px-2.5 py-0.5 text-[11px] text-success'
                    : 'rounded-full border-white/12 bg-white/[0.04] px-2.5 py-0.5 text-[11px] text-muted-foreground'
                }
              >
                {scenarioStatusLabels[scenario.status]}
              </Badge>
              {!canManage && !scenario.isReadOnly ? (
                <Badge
                  variant="outline"
                  className="rounded-full border-white/10 bg-white/[0.03] px-2.5 py-0.5 text-[11px] text-muted-foreground"
                >
                  только чтение
                </Badge>
              ) : null}
              {scenario.isReadOnly ? (
                <Badge
                  variant="outline"
                  className="rounded-full border-warning/35 bg-warning/10 px-2.5 py-0.5 text-[11px] text-warning"
                >
                  <Lock className="size-3" aria-hidden />
                  Только чтение
                </Badge>
              ) : null}
            </div>
            <p className="mt-1 text-xs text-muted-foreground">
              Конструктор ответов · версия {scenario.currentVersion} · изменён{' '}
              {formatDateTime(scenario.updatedAt)}
            </p>
          </div>
        </div>
      </div>

      <ScenarioCanvas
        key={scenario.id}
        workspaceId={workspaceId}
        scenario={scenario}
        canManage={canManage}
        moduleNodes={moduleNodes}
      />
    </div>
  )
}
