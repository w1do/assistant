import { ChevronRight, Menu, PanelLeftClose, PanelLeftOpen } from 'lucide-react'
import { useParams } from 'react-router-dom'

import { useWorkspaces } from '@/features/workspaces/hooks'
import { Button } from '@/shared/ui/button'

import { ProfileMenu } from './app-sidebar'

interface AppTopbarProps {
  onOpenSidebar: () => void
  sidebarCollapsed: boolean
  onToggleSidebar: () => void
}

export function AppTopbar({ onOpenSidebar, sidebarCollapsed, onToggleSidebar }: AppTopbarProps) {
  const { workspaceId } = useParams<{ workspaceId: string }>()
  const { data: workspaces } = useWorkspaces()
  const current = workspaces?.find((workspace) => workspace.id === workspaceId)

  return (
    <header className="sticky top-0 z-30 flex h-16 items-center gap-3 border-b border-white/8 bg-background/55 px-4 backdrop-blur-xl md:px-8">
      <Button
        variant="ghost"
        size="icon"
        className="lg:hidden"
        onClick={onOpenSidebar}
        aria-label="Открыть навигацию"
      >
        <Menu />
      </Button>

      <Button
        variant="ghost"
        size="icon"
        className="hidden lg:inline-flex"
        onClick={onToggleSidebar}
        aria-label={sidebarCollapsed ? 'Развернуть боковую панель' : 'Свернуть боковую панель'}
        aria-expanded={!sidebarCollapsed}
        aria-controls="app-sidebar"
      >
        {sidebarCollapsed ? <PanelLeftOpen aria-hidden /> : <PanelLeftClose aria-hidden />}
      </Button>

      <div className="flex min-w-0 items-center gap-2 text-sm">
        <span className="hidden text-muted-foreground sm:inline">Проекты</span>
        {current ? (
          <>
            <ChevronRight
              className="hidden size-3.5 text-muted-foreground/60 sm:block"
              aria-hidden
            />
            <span className="truncate font-medium text-foreground">{current.name}</span>
          </>
        ) : (
          <span className="truncate font-medium text-foreground sm:hidden">Все проекты</span>
        )}
      </div>

      <div className="ml-auto flex items-center gap-2 lg:hidden">
        <ProfileMenu compact />
      </div>
    </header>
  )
}
