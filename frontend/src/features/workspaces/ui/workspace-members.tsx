import { RefreshCw, TriangleAlert, Users } from 'lucide-react'

import { getErrorMessage } from '@/shared/api/errors'
import { formatDate, getInitials } from '@/shared/lib/format'
import { Button } from '@/shared/ui/button'
import { EmptyState } from '@/shared/ui/empty-state'
import { Skeleton } from '@/shared/ui/skeleton'

import { useWorkspaceMembers } from '../hooks'
import { WorkspaceRoleBadge } from './workspace-role-badge'

export function WorkspaceMembers({ workspaceId }: { workspaceId: string }) {
  const { data, isPending, isError, error, refetch, isFetching } = useWorkspaceMembers(workspaceId)

  if (isPending) {
    return (
      <div className="space-y-2" aria-busy="true">
        {Array.from({ length: 3 }).map((_, index) => (
          <div key={index} className="flex items-center gap-3 rounded-2xl px-3 py-3">
            <Skeleton className="size-9 rounded-full" />
            <div className="flex-1 space-y-2">
              <Skeleton className="h-3.5 w-40" />
              <Skeleton className="h-3 w-56" />
            </div>
            <Skeleton className="h-5 w-20 rounded-full" />
          </div>
        ))}
      </div>
    )
  }

  if (isError) {
    return (
      <EmptyState
        compact
        icon={TriangleAlert}
        title="Не удалось загрузить участников"
        description={getErrorMessage(error)}
        action={
          <Button size="sm" variant="outline" onClick={() => void refetch()} disabled={isFetching}>
            <RefreshCw className={isFetching ? 'animate-spin' : undefined} />
            Повторить
          </Button>
        }
      />
    )
  }

  if (!data || data.length === 0) {
    return (
      <EmptyState
        compact
        icon={Users}
        title="В проекте пока нет участников"
        description="Пригласите коллег по email — они получат доступ после принятия приглашения."
      />
    )
  }

  return (
    <ul className="divide-y divide-white/[0.06]">
      {data.map((member) => (
        <li key={member.userId} className="flex items-center gap-3 px-1 py-3">
          <span className="flex size-9 shrink-0 items-center justify-center rounded-full border border-white/12 bg-white/[0.06] text-xs font-medium">
            {getInitials(member.fullName)}
          </span>
          <div className="min-w-0 flex-1">
            <p className="truncate text-sm font-medium text-foreground">{member.fullName}</p>
            <p className="truncate text-xs text-muted-foreground">{member.email}</p>
          </div>
          <div className="flex shrink-0 flex-col items-end gap-1 sm:flex-row sm:items-center sm:gap-3">
            <WorkspaceRoleBadge role={member.role} />
            <span className="hidden text-xs text-muted-foreground sm:inline">
              с {formatDate(member.createdAt)}
            </span>
          </div>
        </li>
      ))}
    </ul>
  )
}
