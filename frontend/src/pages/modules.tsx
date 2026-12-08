import { ArrowLeft, Puzzle, RefreshCw, TriangleAlert } from 'lucide-react'
import { Link, useParams } from 'react-router-dom'

import { ModulesCatalogPanel } from '@/features/modules/ui/modules-catalog-panel'
import { useWorkspace } from '@/features/workspaces/hooks'
import { getErrorMessage } from '@/shared/api/errors'
import { Button } from '@/shared/ui/button'
import { EmptyState } from '@/shared/ui/empty-state'
import { GlassCard } from '@/shared/ui/glass-card'
import { Skeleton } from '@/shared/ui/skeleton'

function PageSkeleton() {
  return (
    <div className="space-y-6" aria-busy="true">
      <Skeleton className="h-3 w-24" />
      <div className="space-y-2">
        <Skeleton className="h-7 w-48" />
        <Skeleton className="h-3 w-72" />
      </div>
      <Skeleton className="h-32 rounded-3xl" />
      <Skeleton className="h-32 rounded-3xl" />
    </div>
  )
}

export function ModulesPage() {
  const { workspaceId } = useParams<{ workspaceId: string }>()
  const workspaceQuery = useWorkspace(workspaceId)

  if (!workspaceId) {
    return (
      <EmptyState
        icon={TriangleAlert}
        title="Проект не найден"
        description="В адресе отсутствует идентификатор проекта."
        action={
          <Button asChild variant="outline">
            <Link to="/workspaces">Все проекты</Link>
          </Button>
        }
      />
    )
  }

  if (workspaceQuery.isPending) {
    return <PageSkeleton />
  }

  if (workspaceQuery.isError || !workspaceQuery.data) {
    return (
      <EmptyState
        icon={TriangleAlert}
        title="Не удалось открыть модули проекта"
        description={getErrorMessage(
          workspaceQuery.error,
          'Проект не найден или у вашей учётной записи нет к нему доступа.',
        )}
        action={
          <div className="flex flex-wrap justify-center gap-3">
            <Button
              variant="outline"
              onClick={() => void workspaceQuery.refetch()}
              disabled={workspaceQuery.isFetching}
            >
              <RefreshCw className={workspaceQuery.isFetching ? 'animate-spin' : undefined} />
              Повторить
            </Button>
            <Button asChild variant="ghost">
              <Link to="/workspaces">Все проекты</Link>
            </Button>
          </div>
        }
      />
    )
  }

  const workspace = workspaceQuery.data
  const canManage = workspace.role !== 'editor'

  return (
    <div className="space-y-7">
      <div>
        <Link
          to={`/workspaces/${workspaceId}`}
          className="inline-flex items-center gap-1.5 text-xs text-muted-foreground transition-colors hover:text-foreground"
        >
          <ArrowLeft className="size-3.5" aria-hidden />
          Проект «{workspace.name}»
        </Link>

        <div className="mt-4">
          <h1 className="text-2xl font-semibold tracking-tight text-foreground">Модули</h1>
          <p className="mt-1 max-w-2xl text-xs leading-relaxed text-muted-foreground">
            Модули добавляют проекту разделы панели, функции бота и ноды сценариев. Установка
            выполняется на проект, включение — отдельно у каждого ассистента.
          </p>
        </div>
      </div>

      <GlassCard className="p-6">
        <div className="mb-5 flex items-start gap-3">
          <span className="flex size-9 shrink-0 items-center justify-center rounded-xl border border-white/10 bg-white/[0.04] text-primary">
            <Puzzle className="size-4" aria-hidden />
          </span>
          <div>
            <h2 className="text-sm font-semibold text-foreground">Каталог модулей</h2>
            <p className="mt-1 text-xs leading-relaxed text-muted-foreground">
              Доступные модули платформы: источник, версия в каталоге и версия, установленная на
              проект. Данные модуля сохраняются при удалении с проекта.
            </p>
          </div>
        </div>

        <ModulesCatalogPanel workspaceId={workspaceId} canManage={canManage} />
      </GlassCard>
    </div>
  )
}
