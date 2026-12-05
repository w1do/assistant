import { ArrowUpRight, CalendarDays, Hash } from 'lucide-react'
import { Link } from 'react-router-dom'

import type { Workspace } from '@/entities/workspace'
import { formatDate, getInitials } from '@/shared/lib/format'
import { GlassCard } from '@/shared/ui/glass-card'

import { WorkspaceRoleBadge } from './workspace-role-badge'

export function WorkspaceCard({ workspace }: { workspace: Workspace }) {
  return (
    <Link
      to={`/workspaces/${workspace.id}`}
      className="group block rounded-3xl focus-visible:outline-none"
      aria-label={`Открыть проект ${workspace.name}`}
    >
      <GlassCard interactive className="relative h-full overflow-hidden p-5">
        <div
          aria-hidden
          className="absolute inset-x-6 top-0 h-px bg-linear-to-r from-transparent via-white/30 to-transparent opacity-0 transition-opacity duration-300 group-hover:opacity-100"
        />

        <div className="flex items-start justify-between gap-3">
          <div className="flex min-w-0 items-center gap-3">
            <span className="flex size-11 shrink-0 items-center justify-center rounded-2xl border border-white/12 bg-linear-to-br from-primary/35 to-sky-400/15 text-sm font-semibold tracking-wide text-foreground shadow-[inset_0_1px_0_rgba(255,255,255,0.16)]">
              {getInitials(workspace.name)}
            </span>
            <div className="min-w-0">
              <h3 className="truncate text-base font-semibold text-foreground">{workspace.name}</h3>
              <p className="mt-0.5 flex items-center gap-1 font-mono text-xs text-muted-foreground">
                <Hash className="size-3" aria-hidden />
                <span className="truncate">{workspace.slug}</span>
              </p>
            </div>
          </div>

          <ArrowUpRight
            className="mt-1 size-4 shrink-0 text-muted-foreground opacity-0 transition-all duration-300 group-hover:translate-x-0.5 group-hover:-translate-y-0.5 group-hover:text-foreground group-hover:opacity-100"
            aria-hidden
          />
        </div>

        <div className="mt-6 flex items-center justify-between gap-2">
          <WorkspaceRoleBadge role={workspace.role} />
          <span className="flex items-center gap-1.5 text-xs text-muted-foreground">
            <CalendarDays className="size-3.5" aria-hidden />
            {formatDate(workspace.createdAt)}
          </span>
        </div>
      </GlassCard>
    </Link>
  )
}
