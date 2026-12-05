import { workspaceRoleLabels, type WorkspaceRole } from '@/entities/workspace'
import { cn } from '@/shared/lib/cn'
import { Badge } from '@/shared/ui/badge'

const roleStyles: Record<WorkspaceRole, string> = {
  owner: 'border-primary/35 bg-primary/15 text-foreground',
  admin: 'border-sky-400/30 bg-sky-400/10 text-sky-100',
  editor: 'border-white/12 bg-white/5 text-muted-foreground',
}

export function WorkspaceRoleBadge({
  role,
  className,
}: {
  role: WorkspaceRole
  className?: string
}) {
  return (
    <Badge
      variant="outline"
      className={cn('rounded-full border px-2.5 py-0.5 text-[11px]', roleStyles[role], className)}
    >
      {workspaceRoleLabels[role]}
    </Badge>
  )
}
