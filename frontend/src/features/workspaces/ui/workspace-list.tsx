import { FolderPlus, RefreshCw, TriangleAlert } from 'lucide-react'

import { getErrorMessage } from '@/shared/api/errors'
import { Button } from '@/shared/ui/button'
import { EmptyState } from '@/shared/ui/empty-state'
import { Skeleton } from '@/shared/ui/skeleton'

import { useWorkspaces } from '../hooks'
import { WorkspaceCard } from './workspace-card'

function WorkspaceCardSkeleton() {
  return (
    <div className="glass-subtle rounded-3xl p-5" aria-hidden>
      <div className="flex items-center gap-3">
        <Skeleton className="size-11 rounded-2xl" />
        <div className="flex-1 space-y-2">
          <Skeleton className="h-4 w-2/3" />
          <Skeleton className="h-3 w-1/3" />
        </div>
      </div>
      <div className="mt-6 flex items-center justify-between">
        <Skeleton className="h-5 w-24 rounded-full" />
        <Skeleton className="h-3 w-20" />
      </div>
    </div>
  )
}

interface WorkspaceListProps {
  onCreate: () => void
}

export function WorkspaceList({ onCreate }: WorkspaceListProps) {
  const { data, isPending, isError, error, refetch, isFetching } = useWorkspaces()

  if (isPending) {
    return (
      <div
        className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3"
        aria-busy="true"
        aria-label="Загрузка проектов"
      >
        {Array.from({ length: 3 }).map((_, index) => (
          <WorkspaceCardSkeleton key={index} />
        ))}
      </div>
    )
  }

  if (isError) {
    return (
      <EmptyState
        icon={TriangleAlert}
        title="Не удалось загрузить проекты"
        description={getErrorMessage(error, 'Сервер не отвечает. Проверьте подключение.')}
        action={
          <Button variant="outline" onClick={() => void refetch()} disabled={isFetching}>
            <RefreshCw className={isFetching ? 'animate-spin' : undefined} />
            Попробовать снова
          </Button>
        }
      />
    )
  }

  if (!data || data.length === 0) {
    return (
      <EmptyState
        icon={FolderPlus}
        title="Пока нет ни одного проекта"
        description="Проект — это пространство для Telegram-ассистентов, базы знаний и пользователей бота. Создайте первый проект, чтобы начать."
        action={
          <Button onClick={onCreate}>
            <FolderPlus />
            Создать проект
          </Button>
        }
      />
    )
  }

  return (
    <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
      {data.map((workspace) => (
        <WorkspaceCard key={workspace.id} workspace={workspace} />
      ))}

      <button
        type="button"
        onClick={onCreate}
        className="group flex min-h-36 flex-col items-center justify-center gap-2 rounded-3xl border border-dashed border-white/12 bg-white/[0.015] px-5 py-6 text-sm text-muted-foreground transition-colors hover:border-primary/35 hover:bg-primary/[0.06] hover:text-foreground focus-visible:outline-none"
      >
        <span className="flex size-10 items-center justify-center rounded-2xl border border-white/10 bg-white/[0.04] transition-colors group-hover:border-primary/30 group-hover:bg-primary/10">
          <FolderPlus className="size-4" aria-hidden />
        </span>
        Создать проект
      </button>
    </div>
  )
}
