import { Plus } from 'lucide-react'
import { useState } from 'react'

import { useAuth } from '@/features/auth/auth-context'
import { CreateWorkspaceDialog } from '@/features/workspaces/ui/create-workspace-dialog'
import { WorkspaceList } from '@/features/workspaces/ui/workspace-list'
import { getFirstName } from '@/shared/lib/format'
import { Button } from '@/shared/ui/button'

export function WorkspacesPage() {
  const { user } = useAuth()
  const [createOpen, setCreateOpen] = useState(false)

  return (
    <div className="space-y-8">
      <div className="flex flex-col gap-5 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <p className="text-[11px] tracking-[0.22em] text-muted-foreground uppercase">Проекты</p>
          <h1 className="mt-2 text-2xl font-semibold tracking-tight text-foreground sm:text-3xl">
            Здравствуйте, {getFirstName(user?.fullName ?? 'коллега')}
          </h1>
          <p className="mt-2 max-w-xl text-sm leading-relaxed text-muted-foreground">
            Каждый проект — отдельное пространство для Telegram-ассистентов, базы знаний и
            пользователей бота.
          </p>
        </div>

        <Button size="lg" onClick={() => setCreateOpen(true)}>
          <Plus />
          Создать проект
        </Button>
      </div>

      <WorkspaceList onCreate={() => setCreateOpen(true)} />

      <CreateWorkspaceDialog open={createOpen} onOpenChange={setCreateOpen} />
    </div>
  )
}
