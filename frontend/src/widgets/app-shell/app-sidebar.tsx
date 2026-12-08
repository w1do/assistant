import type { LucideIcon } from 'lucide-react'
import {
  BookOpen,
  Bot,
  ChevronDown,
  LayoutGrid,
  Plus,
  Puzzle,
  Send,
  ShieldCheck,
  Users,
  Workflow,
} from 'lucide-react'
import type { ReactNode } from 'react'
import { Link, matchPath, NavLink, useLocation, useParams, useSearchParams } from 'react-router-dom'

import { isModuleInstalled } from '@/entities/module'
import { useAuth } from '@/features/auth/auth-context'
import { useLogout } from '@/features/auth/hooks'
import { useWorkspaceModules } from '@/features/modules/hooks'
import { useWorkspaces } from '@/features/workspaces/hooks'
import {
  collectModuleNavigation,
  registeredModules,
  workspacePageHref,
  type ModuleWorkspacePage,
} from '@/modules'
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

import { useNavSections } from './use-nav-sections'
import { WorkspaceSwitcher } from './workspace-switcher'

const NAV_SECTIONS_STORAGE_KEY = 'assistant-platform:nav-sections'

/** Маршрут страницы модуля уровня проекта: ключ модуля и ключ страницы из реестра. */
export const MODULE_PAGE_ROUTE = '/workspaces/:workspaceId/m/:moduleKey/:pageKey'

const navItemClass =
  'group flex items-center gap-3 rounded-xl border border-transparent px-3 py-2.5 text-sm transition-colors'
const navItemActiveClass =
  'border-white/10 bg-white/[0.07] text-foreground shadow-[inset_0_1px_0_rgba(255,255,255,0.08)]'
const navItemIdleClass = 'text-muted-foreground hover:bg-white/[0.04] hover:text-foreground'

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
  const { isOpen, toggle } = useNavSections(NAV_SECTIONS_STORAGE_KEY)
  const modulesQuery = useWorkspaceModules(workspaceId)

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

  const installedModules = (modulesQuery.data ?? []).filter(isModuleInstalled)
  const moduleNav = collectModuleNavigation(
    registeredModules,
    installedModules.map((module) => module.key),
  ).map((entry) => ({
    key: entry.module.key,
    name:
      installedModules.find((module) => module.key === entry.module.key)?.name ?? entry.module.key,
    icon: entry.module.icon ?? Puzzle,
    pages: entry.pages,
  }))

  const modulePage = matchPath({ path: MODULE_PAGE_ROUTE, end: true }, location.pathname)
  const activeModuleKey = modulePage?.params.moduleKey ?? null

  return (
    <div className="flex h-full flex-col gap-6 p-4">
      <div className="px-1 pt-2">
        <Brand />
      </div>

      <WorkspaceSwitcher onNavigate={onNavigate} />

      <nav className="flex-1 space-y-5 overflow-y-auto">
        <NavSection
          id="core"
          title="Основное"
          open={isOpen('core', true)}
          onToggle={() => toggle('core', true)}
        >
          <NavLink
            to="/workspaces"
            end
            onClick={onNavigate}
            className={({ isActive }) =>
              cn(navItemClass, isActive ? navItemActiveClass : navItemIdleClass)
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
        </NavSection>

        <NavSection
          id="modules"
          title="Модули"
          // Страница модуля открыта — группу показываем, даже если её свернули раньше.
          open={isOpen('modules', true) || activeModuleKey !== null}
          onToggle={() => toggle('modules', true)}
        >
          {modulesQuery.isPending ? null : installedModules.length === 0 ? (
            <WorkspaceNavItem
              icon={Plus}
              label="Подключить модуль"
              to={workspaceId ? `/workspaces/${workspaceId}/modules` : null}
              active={false}
              onNavigate={onNavigate}
              muted
            />
          ) : (
            moduleNav.map((module) => (
              <ModuleNavItem
                // Раскрытие модуля запоминается, а при открытой странице он раскрыт всегда.
                open={isOpen(`module:${module.key}`, false)}
                onToggle={() => toggle(`module:${module.key}`, false)}
                active={activeModuleKey === module.key}
                key={module.key}
                name={module.name}
                icon={module.icon}
                workspaceId={workspaceId}
                pages={module.pages}
                onNavigate={onNavigate}
              />
            ))
          )}
        </NavSection>

        <NavSection
          id="system"
          title="Системные"
          open={isOpen('system', true)}
          onToggle={() => toggle('system', true)}
        >
          <WorkspaceNavItem
            icon={Puzzle}
            label="Каталог модулей"
            to={workspaceId ? `/workspaces/${workspaceId}/modules` : null}
            active={modulesActive}
            onNavigate={onNavigate}
          />
          {user?.isSuperadmin ? (
            <NavLink
              to="/admin"
              onClick={onNavigate}
              className={({ isActive }) =>
                cn(navItemClass, isActive ? navItemActiveClass : navItemIdleClass)
              }
            >
              <span className="flex size-7 items-center justify-center rounded-lg border border-white/10 bg-white/[0.04]">
                <ShieldCheck className="size-3.5" aria-hidden />
              </span>
              Админ-панель
            </NavLink>
          ) : null}
        </NavSection>
      </nav>

      <div className="border-t border-white/8 pt-3">
        <ProfileMenu />
      </div>
    </div>
  )
}

function NavSection({
  id,
  title,
  open,
  onToggle,
  children,
}: {
  id: string
  title: string
  open: boolean
  onToggle: () => void
  children: ReactNode
}) {
  return (
    <div className="space-y-1">
      <button
        type="button"
        aria-expanded={open}
        aria-controls={`nav-section-${id}`}
        onClick={onToggle}
        className="flex w-full items-center justify-between gap-2 rounded-lg px-3 pb-1 text-[11px] tracking-[0.18em] text-muted-foreground/70 uppercase transition-colors hover:text-foreground"
      >
        {title}
        <ChevronDown
          className={cn('size-3.5 transition-transform', !open && '-rotate-90')}
          aria-hidden
        />
      </button>
      {open ? (
        <div id={`nav-section-${id}`} className="space-y-1">
          {children}
        </div>
      ) : null}
    </div>
  )
}

function ModuleNavItem({
  name,
  icon: Icon,
  workspaceId,
  pages,
  active,
  open,
  onToggle,
  onNavigate,
}: {
  name: string
  icon: LucideIcon
  workspaceId?: string
  pages: ModuleWorkspacePage[]
  active: boolean
  open: boolean
  onToggle: () => void
  onNavigate?: () => void
}) {
  const expanded = open || active

  return (
    <div>
      <button
        type="button"
        aria-expanded={expanded}
        onClick={onToggle}
        className={cn(
          'flex w-full items-center gap-3 rounded-xl border px-3 py-2.5 text-sm transition-colors',
          active ? navItemActiveClass : cn('border-transparent', navItemIdleClass),
        )}
      >
        <span className="flex size-7 items-center justify-center rounded-lg border border-white/10 bg-white/[0.04]">
          <Icon className="size-3.5" aria-hidden />
        </span>
        <span className="flex-1 truncate text-left">{name}</span>
        <ChevronDown
          className={cn('size-3.5 transition-transform', !expanded && '-rotate-90')}
          aria-hidden
        />
      </button>

      {expanded ? (
        <div className="mt-1 ml-6 space-y-1 border-l border-white/8 pl-3">
          {pages.map((page) =>
            workspaceId ? (
              <NavLink
                key={page.id}
                to={workspacePageHref(page, workspaceId)}
                end
                onClick={onNavigate}
                className={({ isActive }) =>
                  cn(
                    'block rounded-lg px-3 py-1.5 text-[13px] transition-colors',
                    isActive
                      ? 'bg-white/[0.06] text-foreground'
                      : 'text-muted-foreground hover:bg-white/[0.04] hover:text-foreground',
                  )
                }
              >
                {page.label}
              </NavLink>
            ) : null,
          )}
        </div>
      ) : null}
    </div>
  )
}

function WorkspaceNavItem({
  icon: Icon,
  label,
  to,
  active,
  onNavigate,
  muted = false,
}: {
  icon: LucideIcon
  label: string
  to: string | null
  active: boolean
  onNavigate?: () => void
  muted?: boolean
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
        navItemClass,
        active ? navItemActiveClass : cn(navItemIdleClass, muted && 'text-muted-foreground/80'),
      )}
    >
      <span
        className={cn(
          'flex size-7 items-center justify-center rounded-lg border border-white/10 bg-white/[0.04]',
          muted && !active && 'border-dashed border-white/12 bg-white/[0.02]',
        )}
      >
        <Icon className="size-3.5" aria-hidden />
      </span>
      {label}
    </Link>
  )
}
