import { Check, ChevronsUpDown, FolderKanban, LayoutGrid } from 'lucide-react'
import { Link, useParams } from 'react-router-dom'

import { workspaceRoleLabels } from '@/entities/workspace'
import { useWorkspaces } from '@/features/workspaces/hooks'
import { getInitials } from '@/shared/lib/format'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '@/shared/ui/dropdown-menu'

export function WorkspaceSwitcher({ onNavigate }: { onNavigate?: () => void }) {
  const { workspaceId } = useParams<{ workspaceId: string }>()
  const { data: workspaces, isPending } = useWorkspaces()

  const current = workspaces?.find((workspace) => workspace.id === workspaceId)

  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <button
          type="button"
          className="glass-subtle flex w-full items-center gap-3 rounded-2xl p-2.5 text-left transition-colors hover:border-white/18 hover:bg-white/[0.06] focus-visible:outline-none"
        >
          <span className="flex size-9 shrink-0 items-center justify-center rounded-xl border border-white/12 bg-linear-to-br from-primary/30 to-sky-400/10 text-xs font-semibold">
            {current ? getInitials(current.name) : <LayoutGrid className="size-4" aria-hidden />}
          </span>
          <span className="min-w-0 flex-1">
            <span className="block truncate text-sm font-medium text-foreground">
              {current?.name ?? 'Все проекты'}
            </span>
            <span className="block truncate text-xs text-muted-foreground">
              {current ? workspaceRoleLabels[current.role] : 'Выберите проект'}
            </span>
          </span>
          <ChevronsUpDown className="size-4 shrink-0 text-muted-foreground" aria-hidden />
        </button>
      </DropdownMenuTrigger>

      <DropdownMenuContent
        align="start"
        className="glass-panel max-h-80 w-64 overflow-y-auto border-white/12"
      >
        <DropdownMenuLabel className="text-[11px] tracking-[0.16em] text-muted-foreground uppercase">
          Проекты
        </DropdownMenuLabel>

        {isPending ? (
          <DropdownMenuItem disabled>Загружаем проекты…</DropdownMenuItem>
        ) : workspaces && workspaces.length > 0 ? (
          workspaces.map((workspace) => (
            <DropdownMenuItem key={workspace.id} asChild>
              <Link to={`/workspaces/${workspace.id}`} onClick={onNavigate}>
                <span className="flex size-6 items-center justify-center rounded-lg border border-white/10 bg-white/[0.04] text-[10px] font-medium">
                  {getInitials(workspace.name)}
                </span>
                <span className="min-w-0 flex-1">
                  <span className="block truncate">{workspace.name}</span>
                  <span className="block truncate text-[11px] text-muted-foreground">
                    {workspaceRoleLabels[workspace.role]}
                  </span>
                </span>
                {workspace.id === workspaceId ? (
                  <Check className="size-3.5 text-primary" aria-hidden />
                ) : null}
              </Link>
            </DropdownMenuItem>
          ))
        ) : (
          <DropdownMenuItem disabled>
            <FolderKanban />
            Пока нет проектов
          </DropdownMenuItem>
        )}

        <DropdownMenuSeparator />
        <DropdownMenuItem asChild>
          <Link to="/workspaces" onClick={onNavigate}>
            <LayoutGrid />
            Все проекты
          </Link>
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  )
}
