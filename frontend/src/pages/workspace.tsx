import {
  ArrowLeft,
  BookOpen,
  Bot,
  RefreshCw,
  Send,
  Settings2,
  TriangleAlert,
  Users,
  Wallet,
  Workflow,
} from 'lucide-react'
import type { LucideIcon } from 'lucide-react'
import { Link, useParams, useSearchParams } from 'react-router-dom'

import type { WorkspaceDetails } from '@/entities/workspace'
import { AssistantsPanel } from '@/widgets/assistants-panel/assistants-panel'
import { WorkspaceBillingPanel } from '@/features/billing/ui/workspace-billing-panel'
import { WorkspaceBroadcastsPanel } from '@/features/engagement/ui/workspace-broadcasts-panel'
import { WorkspaceUsersPanel } from '@/features/engagement/ui/workspace-users-panel'
import { WorkspaceKnowledgePanel } from '@/features/knowledge/ui/workspace-knowledge-panel'
import { ScenariosPanel } from '@/features/scenarios/ui/scenarios-panel'
import { useWorkspace } from '@/features/workspaces/hooks'
import { WorkspaceDangerZone } from '@/features/workspaces/ui/workspace-danger-zone'
import { WorkspaceInvites } from '@/features/workspaces/ui/workspace-invites'
import { WorkspaceMembers } from '@/features/workspaces/ui/workspace-members'
import { WorkspaceRoleBadge } from '@/features/workspaces/ui/workspace-role-badge'
import { WorkspaceSettingsForm } from '@/features/workspaces/ui/workspace-settings-form'
import { getErrorMessage } from '@/shared/api/errors'
import { formatDate, getInitials } from '@/shared/lib/format'
import { Button } from '@/shared/ui/button'
import { EmptyState } from '@/shared/ui/empty-state'
import { GlassCard } from '@/shared/ui/glass-card'
import { Skeleton } from '@/shared/ui/skeleton'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/shared/ui/tabs'

const TABS = [
  { value: 'assistants', label: 'Ассистенты', icon: Bot },
  { value: 'scenarios', label: 'Сценарии', icon: Workflow },
  { value: 'knowledge', label: 'База знаний', icon: BookOpen },
  { value: 'users', label: 'Пользователи', icon: Users },
  { value: 'broadcasts', label: 'Рассылки', icon: Send },
  { value: 'billing', label: 'Баланс', icon: Wallet },
  { value: 'settings', label: 'Настройки', icon: Settings2 },
] as const

type TabValue = (typeof TABS)[number]['value']

function isTabValue(value: string | null): value is TabValue {
  return TABS.some((tab) => tab.value === value)
}

function WorkspaceHeaderSkeleton() {
  return (
    <div className="space-y-4" aria-busy="true">
      <Skeleton className="h-3 w-24" />
      <div className="flex items-center gap-4">
        <Skeleton className="size-14 rounded-2xl" />
        <div className="space-y-2">
          <Skeleton className="h-7 w-56" />
          <Skeleton className="h-3 w-28" />
        </div>
      </div>
      <Skeleton className="h-12 w-full max-w-xl rounded-2xl" />
    </div>
  )
}

function SectionHeading({
  icon: Icon,
  title,
  description,
}: {
  icon: LucideIcon
  title: string
  description: string
}) {
  return (
    <div className="mb-5 flex items-start gap-3">
      <span className="flex size-9 shrink-0 items-center justify-center rounded-xl border border-white/10 bg-white/[0.04] text-primary">
        <Icon className="size-4" aria-hidden />
      </span>
      <div>
        <h2 className="text-sm font-semibold text-foreground">{title}</h2>
        <p className="mt-1 text-xs leading-relaxed text-muted-foreground">{description}</p>
      </div>
    </div>
  )
}

function WorkspaceSettingsTab({
  workspace,
  canManage,
}: {
  workspace: WorkspaceDetails
  canManage: boolean
}) {
  return (
    <div className="space-y-5">
      <GlassCard className="p-6">
        <SectionHeading
          icon={Settings2}
          title="Профиль проекта"
          description="Название проекта, ключ OpenCode Go и модели ИИ. Переопределения проекта действуют вместо значений платформы по умолчанию."
        />
        <WorkspaceSettingsForm workspace={workspace} canManage={canManage} />
      </GlassCard>

      <GlassCard className="p-6">
        <SectionHeading
          icon={Users}
          title="Команда"
          description="Участники проекта и их роли: владелец, администратор, редактор."
        />
        <WorkspaceMembers workspaceId={workspace.id} />
      </GlassCard>

      <GlassCard className="p-6">
        <SectionHeading
          icon={Users}
          title="Приглашения"
          description="Пригласите коллег по email и выберите роль. Приглашение действует ограниченное время."
        />
        <WorkspaceInvites workspaceId={workspace.id} canManage={canManage} />
      </GlassCard>

      {workspace.role === 'owner' ? (
        <GlassCard className="p-6">
          <SectionHeading
            icon={TriangleAlert}
            title="Опасная зона"
            description="Необратимые действия с проектом. Доступны только владельцу."
          />
          <WorkspaceDangerZone workspace={workspace} />
        </GlassCard>
      ) : null}
    </div>
  )
}

function WorkspaceContent({ workspace }: { workspace: WorkspaceDetails }) {
  const [searchParams, setSearchParams] = useSearchParams()
  const requestedTab = searchParams.get('tab')
  const activeTab: TabValue = isTabValue(requestedTab) ? requestedTab : 'assistants'
  const canManage = workspace.role !== 'editor'

  const handleTabChange = (value: string) => {
    const nextParams = new URLSearchParams(searchParams)
    if (value === 'assistants') {
      nextParams.delete('tab')
    } else {
      nextParams.set('tab', value)
    }
    setSearchParams(nextParams, { replace: true })
  }

  return (
    <Tabs value={activeTab} onValueChange={handleTabChange} className="space-y-6">
      <TabsList className="h-auto w-full flex-wrap justify-start gap-1 rounded-2xl border border-white/8 bg-white/[0.04] p-1.5 backdrop-blur-xl sm:w-fit">
        {TABS.map((tab) => (
          <TabsTrigger
            key={tab.value}
            value={tab.value}
            className="flex-none gap-2 rounded-xl px-3 py-2"
          >
            <tab.icon className="size-4" aria-hidden />
            {tab.label}
          </TabsTrigger>
        ))}
      </TabsList>

      <TabsContent value="assistants">
        <AssistantsPanel workspaceId={workspace.id} canManage={canManage} />
      </TabsContent>

      <TabsContent value="scenarios">
        <ScenariosPanel workspaceId={workspace.id} canManage={canManage} />
      </TabsContent>

      <TabsContent value="knowledge">
        <WorkspaceKnowledgePanel workspaceId={workspace.id} />
      </TabsContent>

      <TabsContent value="users">
        <WorkspaceUsersPanel workspaceId={workspace.id} canManage={canManage} />
      </TabsContent>

      <TabsContent value="broadcasts">
        <WorkspaceBroadcastsPanel workspaceId={workspace.id} canManage={canManage} />
      </TabsContent>

      <TabsContent value="billing">
        <GlassCard className="p-6">
          <SectionHeading
            icon={Wallet}
            title="Баланс и списания"
            description="Один баланс на аккаунт для всех ассистентов и каналов. Стоимость запроса списывается после успешного ответа."
          />
          <WorkspaceBillingPanel
            workspaceId={workspace.id}
            canManagePromo={workspace.role === 'owner'}
          />
        </GlassCard>
      </TabsContent>

      <TabsContent value="settings">
        <WorkspaceSettingsTab workspace={workspace} canManage={canManage} />
      </TabsContent>
    </Tabs>
  )
}

export function WorkspacePage() {
  const { workspaceId } = useParams<{ workspaceId: string }>()
  const {
    data: workspace,
    isPending,
    isError,
    error,
    refetch,
    isFetching,
  } = useWorkspace(workspaceId)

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

  if (isPending) {
    return <WorkspaceHeaderSkeleton />
  }

  if (isError || !workspace) {
    return (
      <EmptyState
        icon={TriangleAlert}
        title="Не удалось открыть проект"
        description={getErrorMessage(
          error,
          'Проект не найден или у вашей учётной записи нет к нему доступа.',
        )}
        action={
          <div className="flex flex-wrap justify-center gap-3">
            <Button variant="outline" onClick={() => void refetch()} disabled={isFetching}>
              <RefreshCw className={isFetching ? 'animate-spin' : undefined} />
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

  const role = workspace.role

  return (
    <div className="space-y-8">
      <div>
        <Link
          to="/workspaces"
          className="inline-flex items-center gap-1.5 text-xs text-muted-foreground transition-colors hover:text-foreground"
        >
          <ArrowLeft className="size-3.5" aria-hidden />
          Все проекты
        </Link>

        <div className="mt-4 flex flex-wrap items-center gap-4">
          <span className="flex size-14 items-center justify-center rounded-2xl border border-white/12 bg-linear-to-br from-primary/35 to-sky-400/15 text-lg font-semibold shadow-[inset_0_1px_0_rgba(255,255,255,0.16)]">
            {getInitials(workspace.name)}
          </span>
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-3">
              <h1 className="truncate text-2xl font-semibold tracking-tight text-foreground">
                {workspace.name}
              </h1>
              <WorkspaceRoleBadge role={role} />
            </div>
            <p className="mt-1 font-mono text-xs text-muted-foreground">
              /{workspace.slug} · создан {formatDate(workspace.createdAt)}
            </p>
          </div>
        </div>
      </div>

      <WorkspaceContent workspace={workspace} />
    </div>
  )
}
