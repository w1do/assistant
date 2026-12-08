import type { LucideIcon } from 'lucide-react'
import { BookOpen, Bot, LayoutGrid, Puzzle, Send, ShieldCheck, Users, Workflow } from 'lucide-react'
import { Link, NavLink, useLocation, useParams, useSearchParams } from 'react-router-dom'

import { useAuth } from '@/features/auth/auth-context'
import { useLogout } from '@/features/auth/hooks'
import { useWorkspaces } from '@/features/workspaces/hooks'
import { cn } from '@/shared/lib/cn'
import { getInitials } from '@/shared/lib/format'
import { Brand } from '@/shared/ui/brand'
import { Button } from '@/shared/ui/button'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '@/shared/ui/dropdown-menu'
import { Tooltip, TooltipContent, TooltipTrigger } from '@/shared/ui/tooltip'

import { WorkspaceSwitcher } from './workspace-switcher'

export function ProfileMenu({ compact = false }: { compact?: boolean }) {
  const { user } = useAuth()
  const logout = useLogout()

  const initials = getInitials(user?.fullName ?? '')

  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        {compact ? (
          <Button variant="ghost" size="icon" className="rounded-full" aria-label="Меню профиля">
            <span className="flex size-8 items-center justify-center rounded-full border border-white/12 bg-white/[0.06] text-xs font-medium">
              {initials}
            </span>
          </Button>
        ) : (
          <button
            type="button"
            className="glass-subtle flex w-full items-center gap-3 rounded-2xl p-2.5 text-left transition-colors hover:border-white/18 hover:bg-white/[0.06]"
          >
            <span className="flex size-9 shrink-0 items-center justify-center rounded-full border border-white/12 bg-white/[0.06] text-xs font-medium">
              {initials}
            </span>
            <span className="min-w-0 flex-1">
              <span className="block truncate text-sm font-medium text-foreground">
                {user?.fullName}
              </span>
              <span className="block truncate text-xs text-muted-foreground">{user?.email}</span>
            </span>
          </button>
        )}
      </DropdownMenuTrigger>

      <DropdownMenuContent align="end" className="w-64">
        <DropdownMenuLabel className="font-normal">
          <span className="block truncate text-sm font-medium text-foreground">
            {user?.fullName}
          </span>
          <span className="block truncate text-xs text-muted-foreground">{user?.email}</span>
        </DropdownMenuLabel>
        <DropdownMenuSeparator />
        <DropdownMenuItem
          variant="destructive"
          disabled={logout.isPending}
          onSelect={(event) => {
            event.preventDefault()
            logout.mutate()
          }}
        >
          {logout.isPending ? 'Выходим…' : 'Выйти'}
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  )
}

export function AppSidebar({ onNavigate }: { onNavigate?: () => void }) {
  const { workspaceId, assistantId } = useParams<{
    workspaceId?: string
    assistantId?: string
  }>()
  const location = useLocation()
  const [searchParams] = useSearchParams()
  const { data: workspaces } = useWorkspaces()
  const { user } = useAuth()
  const currentWorkspace = workspaces?.find((workspace) => workspace.id === workspaceId)
  const canManageEngagement = currentWorkspace ? currentWorkspace.role !== 'editor' : true
  const activeTab = searchParams.get('tab')
  const isAssistantPage = location.pathname.includes('/assistants/')
  const isScenarioPage = location.pathname.includes('/scenarios/')
  const isModulesPage = location.pathname.endsWith('/modules')
  const assistantsActive =
    Boolean(workspaceId) &&
    !isScenarioPage &&
    !isModulesPage &&
    (isAssistantPage ? activeTab !== 'knowledge' : !activeTab || activeTab === 'assistants')
  const scenariosActive = Boolean(workspaceId) && (isScenarioPage || activeTab === 'scenarios')
  const knowledgeActive = Boolean(workspaceId) && activeTab === 'knowledge'
  const modulesActive = Boolean(workspaceId) && isModulesPage
  const usersActive = Boolean(workspaceId) && activeTab === 'users'
  const broadcastsActive = Boolean(workspaceId) && activeTab === 'broadcasts'
  const assistantBase =
    workspaceId && assistantId ? `/workspaces/${workspaceId}/assistants/${assistantId}` : null
  const usersTo = assistantBase
    ? `${assistantBase}?tab=users`
    : workspaceId
      ? `/workspaces/${workspaceId}?tab=users`
      : null
  const broadcastsTo = assistantBase
    ? `${assistantBase}?tab=broadcasts`
    : workspaceId
      ? `/workspaces/${workspaceId}?tab=broadcasts`
      : null

  return (
    <div className="flex h-full flex-col gap-6 p-4">
      <div className="px-1 pt-2">
        <Brand />
      </div>

      <WorkspaceSwitcher onNavigate={onNavigate} />

      <nav className="flex-1 space-y-6 overflow-y-auto">
        <div className="space-y-1">
          <p className="px-3 pb-1 text-[11px] tracking-[0.18em] text-muted-foreground/70 uppercase">
            Рабочее пространство
          </p>
          <NavLink
            to="/workspaces"
            end
            onClick={onNavigate}
            className={({ isActive }) =>
              cn(
                'group flex items-center gap-3 rounded-xl border border-transparent px-3 py-2.5 text-sm transition-colors',
                isActive
                  ? 'border-white/10 bg-white/[0.07] text-foreground shadow-[inset_0_1px_0_rgba(255,255,255,0.08)]'
                  : 'text-muted-foreground hover:bg-white/[0.04] hover:text-foreground',
              )
            }
          >
            <span className="flex size-7 items-center justify-center rounded-lg border border-white/10 bg-white/[0.04]">
              <LayoutGrid className="size-3.5" aria-hidden />
            </span>
            Проекты
          </NavLink>

          <WorkspaceNavItem
            icon={Bot}
            label="Ассистенты"
            to={workspaceId ? `/workspaces/${workspaceId}?tab=assistants` : null}
            active={assistantsActive}
            onNavigate={onNavigate}
          />
          <WorkspaceNavItem
            icon={Workflow}
            label="Конструктор ответов"
            to={workspaceId ? `/workspaces/${workspaceId}?tab=scenarios` : null}
            active={scenariosActive}
            onNavigate={onNavigate}
          />
          <WorkspaceNavItem
            icon={BookOpen}
            label="База знаний"
            to={workspaceId ? `/workspaces/${workspaceId}?tab=knowledge` : null}
            active={knowledgeActive}
            onNavigate={onNavigate}
          />
          <WorkspaceNavItem
            icon={Puzzle}
            label="Модули"
            to={workspaceId ? `/workspaces/${workspaceId}/modules` : null}
            active={modulesActive}
            onNavigate={onNavigate}
          />
          {canManageEngagement ? (
            <>
              <WorkspaceNavItem
                icon={Users}
                label="Пользователи бота"
                to={usersTo}
                active={usersActive}
                onNavigate={onNavigate}
              />
              <WorkspaceNavItem
                icon={Send}
                label="Рассылки"
                to={broadcastsTo}
                active={broadcastsActive}
                onNavigate={onNavigate}
              />
            </>
          ) : null}
        </div>

        {user?.isSuperadmin ? (
          <div className="space-y-1">
            <p className="px-3 pb-1 text-[11px] tracking-[0.18em] text-muted-foreground/70 uppercase">
              Платформа
            </p>
            <NavLink
              to="/admin"
              onClick={onNavigate}
              className={({ isActive }) =>
                cn(
                  'group flex items-center gap-3 rounded-xl border border-transparent px-3 py-2.5 text-sm transition-colors',
                  isActive
                    ? 'border-white/10 bg-white/[0.07] text-foreground shadow-[inset_0_1px_0_rgba(255,255,255,0.08)]'
                    : 'text-muted-foreground hover:bg-white/[0.04] hover:text-foreground',
                )
              }
            >
              <span className="flex size-7 items-center justify-center rounded-lg border border-white/10 bg-white/[0.04]">
                <ShieldCheck className="size-3.5" aria-hidden />
              </span>
              Админ-панель
            </NavLink>
          </div>
        ) : null}
      </nav>

      <div className="border-t border-white/8 pt-3">
        <ProfileMenu />
      </div>
    </div>
  )
}

function WorkspaceNavItem({
  icon: Icon,
  label,
  to,
  active,
  onNavigate,
}: {
  icon: LucideIcon
  label: string
  to: string | null
  active: boolean
  onNavigate?: () => void
}) {
  if (!to) {
    return (
      <Tooltip>
        <TooltipTrigger asChild>
          <div
            aria-disabled="true"
            className="flex cursor-not-allowed items-center gap-3 rounded-xl px-3 py-2.5 text-sm text-muted-foreground/55"
          >
            <span className="flex size-7 items-center justify-center rounded-lg border border-white/[0.06] bg-white/[0.02]">
              <Icon className="size-3.5" aria-hidden />
            </span>
            <span className="flex-1">{label}</span>
          </div>
        </TooltipTrigger>
        <TooltipContent side="right">Откройте проект, чтобы перейти к разделу</TooltipContent>
      </Tooltip>
    )
  }

  return (
    <Link
      to={to}
      onClick={onNavigate}
      aria-current={active ? 'page' : undefined}
      className={cn(
        'group flex items-center gap-3 rounded-xl border border-transparent px-3 py-2.5 text-sm transition-colors',
        active
          ? 'border-white/10 bg-white/[0.07] text-foreground shadow-[inset_0_1px_0_rgba(255,255,255,0.08)]'
          : 'text-muted-foreground hover:bg-white/[0.04] hover:text-foreground',
      )}
    >
      <span className="flex size-7 items-center justify-center rounded-lg border border-white/10 bg-white/[0.04]">
        <Icon className="size-3.5" aria-hidden />
      </span>
      {label}
    </Link>
  )
}
