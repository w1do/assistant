import {
  ArrowLeft,
  BookOpen,
  FlaskConical,
  Inbox,
  KeyRound,
  Puzzle,
  RefreshCw,
  Repeat,
  ScrollText,
  Send,
  Settings2,
  TriangleAlert,
  Users,
  Webhook,
  Workflow,
} from 'lucide-react'
import type { LucideIcon } from 'lucide-react'
import { Suspense, type ComponentType } from 'react'
import { Link, useParams, useSearchParams } from 'react-router-dom'

import {
  AssistantAvatar,
  assistantLanguageLabels,
  assistantToneLabels,
  webhookStatusLabels,
} from '@/entities/assistant'
import { useAssistant } from '@/features/assistants/hooks'
import { ApiAccessPanel } from '@/features/api-access/ui/api-access-panel'
import { AvatarUploader } from '@/features/assistants/ui/assistant-avatar'
import { AssistantReactivationForm } from '@/features/assistants/ui/reactivation-form'
import { AssistantSettingsForm } from '@/features/assistants/ui/assistant-settings-form'
import { AssistantTestChat } from '@/features/assistants/ui/assistant-test-chat'
import { TelegramTestButton } from '@/features/assistants/ui/telegram-test-button'
import { AssistantBroadcastsPanel } from '@/features/engagement/ui/assistant-broadcasts-panel'
import { AssistantUsersPanel } from '@/features/engagement/ui/assistant-users-panel'
import { AssistantKnowledgePanel } from '@/features/knowledge/ui/assistant-knowledge-panel'
import { LeadsPanel } from '@/features/leads/ui/leads-panel'
import { useAssistantModules } from '@/features/modules/hooks'
import { AssistantModulesPanel } from '@/features/modules/ui/assistant-modules-panel'
import { AssistantScenariosPanel } from '@/features/scenarios/ui/assistant-scenarios-panel'
import { RequestLogsPanel } from '@/features/request-logs/ui/request-logs-panel'
import { useWorkspace } from '@/features/workspaces/hooks'
import {
  collectAssistantTabs,
  registeredModules,
  selectModules,
  type ModuleAssistantSettingsProps,
} from '@/modules'
import { getErrorMessage } from '@/shared/api/errors'
import { cn } from '@/shared/lib/cn'
import { Badge } from '@/shared/ui/badge'
import { Button } from '@/shared/ui/button'
import { EmptyState } from '@/shared/ui/empty-state'
import { GlassCard } from '@/shared/ui/glass-card'
import { Skeleton } from '@/shared/ui/skeleton'
import { Tabs, TabsContent } from '@/shared/ui/tabs'

import { AssistantTabBar } from './assistant-tabs'

interface AssistantTab {
  value: string
  label: string
  icon: LucideIcon
}

/** Основные вкладки: всегда видны и не скроллятся. */
const CORE_TABS: AssistantTab[] = [
  { value: 'settings', label: 'Настройки', icon: Settings2 },
  { value: 'scenarios', label: 'Сценарии', icon: Workflow },
  { value: 'knowledge', label: 'База знаний', icon: BookOpen },
  { value: 'users', label: 'Пользователи', icon: Users },
  { value: 'leads', label: 'Заявки', icon: Inbox },
  { value: 'broadcasts', label: 'Рассылки', icon: Send },
]

/** Служебные вкладки: меню «Ещё» полосы вкладок. */
const SERVICE_TABS: AssistantTab[] = [
  { value: 'api', label: 'API-доступ', icon: KeyRound },
  { value: 'logs', label: 'Журнал запросов', icon: ScrollText },
  { value: 'test', label: 'Тест', icon: FlaskConical },
  { value: 'reactivation', label: 'Реактивация', icon: Repeat },
]

/** Вкладка настройки модулей: пункт меню «Модули» полосы вкладок. */
const MODULES_TAB: AssistantTab = { value: 'modules', label: 'Модули', icon: Puzzle }

const CORE_TAB_VALUES = [...CORE_TABS, ...SERVICE_TABS, MODULES_TAB].map((tab) => tab.value)

/** Секции настроек модулей из фронтенд-реестра: ключ модуля → компонент. */
const MODULE_SETTINGS_SECTIONS: Record<
  string,
  ComponentType<ModuleAssistantSettingsProps>
> = Object.fromEntries(
  registeredModules.flatMap((module) =>
    module.assistantSettings ? [[module.key, module.assistantSettings] as const] : [],
  ),
)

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

function PageSkeleton() {
  return (
    <div className="space-y-6" aria-busy="true">
      <Skeleton className="h-3 w-32" />
      <div className="flex items-center gap-4">
        <Skeleton className="size-14 rounded-2xl" />
        <div className="space-y-2">
          <Skeleton className="h-7 w-56" />
          <Skeleton className="h-3 w-40" />
        </div>
      </div>
      <Skeleton className="h-11 w-full max-w-xl rounded-2xl" />
      <Skeleton className="h-64 rounded-3xl" />
    </div>
  )
}

export function AssistantPage() {
  const { workspaceId, assistantId } = useParams<{
    workspaceId: string
    assistantId: string
  }>()
  const [searchParams, setSearchParams] = useSearchParams()

  const workspaceQuery = useWorkspace(workspaceId)
  const assistantQuery = useAssistant(workspaceId, assistantId)
  const assistantModulesQuery = useAssistantModules(workspaceId, assistantId)

  const requestedTab = searchParams.get('tab')

  const handleTabChange = (value: string) => {
    const nextParams = new URLSearchParams(searchParams)
    if (value === 'settings') {
      nextParams.delete('tab')
    } else {
      nextParams.set('tab', value)
    }
    setSearchParams(nextParams, { replace: true })
  }

  if (!workspaceId || !assistantId) {
    return (
      <EmptyState
        icon={TriangleAlert}
        title="Ассистент не найден"
        description="В адресе отсутствует идентификатор проекта или ассистента."
        action={
          <Button asChild variant="outline">
            <Link to="/workspaces">Все проекты</Link>
          </Button>
        }
      />
    )
  }

  if (workspaceQuery.isPending || assistantQuery.isPending) {
    return <PageSkeleton />
  }

  if (assistantQuery.isError || !assistantQuery.data) {
    return (
      <EmptyState
        icon={TriangleAlert}
        title="Не удалось открыть ассистента"
        description={getErrorMessage(
          assistantQuery.error,
          'Ассистент не найден или у вашей учётной записи нет доступа.',
        )}
        action={
          <div className="flex flex-wrap justify-center gap-3">
            <Button
              variant="outline"
              onClick={() => void assistantQuery.refetch()}
              disabled={assistantQuery.isFetching}
            >
              <RefreshCw className={assistantQuery.isFetching ? 'animate-spin' : undefined} />
              Повторить
            </Button>
            <Button asChild variant="ghost">
              <Link to={`/workspaces/${workspaceId}?tab=assistants`}>К ассистентам</Link>
            </Button>
          </div>
        }
      />
    )
  }

  const assistant = assistantQuery.data
  const canManage = workspaceQuery.data ? workspaceQuery.data.role !== 'editor' : false
  const canManageKnowledge = Boolean(workspaceQuery.data)
  const coreTabs = canManage
    ? CORE_TABS
    : CORE_TABS.filter((tab) => tab.value !== 'users' && tab.value !== 'broadcasts')
  const serviceTabs = canManage
    ? SERVICE_TABS
    : SERVICE_TABS.filter((tab) => tab.value !== 'api')
  const enabledModuleKeys = (assistantModulesQuery.data ?? [])
    .filter((module) => module.enabled)
    .map((module) => module.key)
  const moduleTabs = collectAssistantTabs(
    selectModules(registeredModules, enabledModuleKeys),
    CORE_TAB_VALUES,
  )
  const moduleTabItems = moduleTabs.map((tab) => ({ value: tab.id, label: tab.label }))
  const availableTabValues = [
    ...coreTabs,
    ...serviceTabs,
    MODULES_TAB,
    ...moduleTabItems,
  ].map((tab) => tab.value)
  const activeTab =
    requestedTab && availableTabValues.includes(requestedTab) ? requestedTab : 'settings'

  return (
    <div className="space-y-7">
      <div>
        <Link
          to={`/workspaces/${workspaceId}?tab=assistants`}
          className="inline-flex items-center gap-1.5 text-xs text-muted-foreground transition-colors hover:text-foreground"
        >
          <ArrowLeft className="size-3.5" aria-hidden />
          Ассистенты проекта
        </Link>

        <div className="mt-4 flex flex-wrap items-center gap-4">
          <AssistantAvatar assistant={assistant} className="size-14 rounded-3xl text-lg" />

          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2.5">
              <h1 className="truncate text-2xl font-semibold tracking-tight text-foreground">
                {assistant.name}
              </h1>
              <Badge
                variant="outline"
                className={cn(
                  'rounded-full border px-2.5 py-0.5 text-[11px]',
                  assistant.isActive
                    ? 'border-success/35 bg-success/12 text-success'
                    : 'border-white/12 bg-white/[0.04] text-muted-foreground',
                )}
              >
                {assistant.isActive ? 'Активен' : 'Выключен'}
              </Badge>
              {!canManage ? (
                <Badge
                  variant="outline"
                  className="rounded-full border-white/10 bg-white/[0.03] text-[11px] text-muted-foreground"
                >
                  настройки: только чтение
                </Badge>
              ) : null}
            </div>
            <p className="mt-1 text-xs text-muted-foreground">
              {assistant.botUsername ? `@${assistant.botUsername}` : 'Бот не подключён'} ·{' '}
              {assistantToneLabels[assistant.tone]} · {assistantLanguageLabels[assistant.language]}
            </p>
          </div>
        </div>

        {assistant.webhookStatus === 'error' ? (
          <div
            role="status"
            className="mt-4 flex items-start gap-2.5 rounded-2xl border border-destructive/30 bg-destructive/10 px-4 py-3 text-sm text-foreground"
          >
            <Webhook className="mt-0.5 size-4 shrink-0 text-destructive" aria-hidden />
            <span>
              {webhookStatusLabels.error}
              {assistant.webhookError ? `: ${assistant.webhookError}` : ''}
            </span>
          </div>
        ) : null}
      </div>

      <Tabs value={activeTab} onValueChange={handleTabChange} className="space-y-5">
        <AssistantTabBar
          value={activeTab}
          onChange={handleTabChange}
          primary={coreTabs}
          service={serviceTabs}
          moduleTabs={moduleTabItems}
          modulesValue={MODULES_TAB.value}
        />

        <TabsContent value="settings">
          <GlassCard className="p-6">
            <SectionHeading
              icon={Settings2}
              title="Профиль и подключение"
              description="Название, токен бота, администраторы, промпт, защита диалога, тон и язык ответов."
            />
            <div className="mb-6 border-b border-white/8 pb-6">
              <AvatarUploader
                workspaceId={workspaceId}
                assistant={assistant}
                canManage={canManage}
              />
            </div>
            <AssistantSettingsForm
              workspaceId={workspaceId}
              assistant={assistant}
              canManage={canManage}
            />
          </GlassCard>
        </TabsContent>

        <TabsContent value="knowledge">
          <GlassCard className="p-6">
            <SectionHeading
              icon={BookOpen}
              title="База знаний"
              description="Документы, по которым ассистент отвечает в Telegram. Индексация идёт в фоне."
            />
            <AssistantKnowledgePanel
              workspaceId={workspaceId}
              assistantId={assistant.id}
              canManage={canManageKnowledge}
              canManageExternalKnowledge={canManage}
            />
          </GlassCard>
        </TabsContent>

        <TabsContent value="scenarios">
          <GlassCard className="p-6">
            <SectionHeading
              icon={Workflow}
              title="Сценарии ответов"
              description="Активированные сценарии проекта и порядок их приоритета. Сценарий выполняется раньше ответа по базе знаний."
            />
            <AssistantScenariosPanel
              workspaceId={workspaceId}
              assistantId={assistant.id}
              canManage={canManage}
            />
          </GlassCard>
        </TabsContent>

        <TabsContent value="users">
          <GlassCard className="p-6">
            <SectionHeading
              icon={Users}
              title="Пользователи бота"
              description="База пользователей Telegram, теги, статус блокировки и история диалогов."
            />
            <AssistantUsersPanel
              workspaceId={workspaceId}
              assistantId={assistant.id}
              canManage={canManage}
            />
          </GlassCard>
        </TabsContent>

        <TabsContent value="leads">
          <GlassCard className="p-6">
            <SectionHeading
              icon={Inbox}
              title="Заявки клиентов"
              description="Заявки из диалога и сценариев: контакт, услуга и удобное время. Карточка уходит администраторам бота, повторную отправку и решение принимает администратор проекта."
            />
            <LeadsPanel
              workspaceId={workspaceId}
              assistantId={assistant.id}
              canManage={canManage}
            />
          </GlassCard>
        </TabsContent>

        <TabsContent value="broadcasts">
          <GlassCard className="p-6">
            <SectionHeading
              icon={Send}
              title="Рассылки"
              description="Сообщения от имени бота по всем пользователям или выбранному тегу."
            />
            <AssistantBroadcastsPanel
              workspaceId={workspaceId}
              assistantId={assistant.id}
              canManage={canManage}
            />
          </GlassCard>
        </TabsContent>

        <TabsContent value="api">
          <GlassCard className="p-6">
            <SectionHeading
              icon={KeyRound}
              title="API-доступ"
              description="Ключ для запросов к ассистенту из Avito, MAX и своих сервисов. Ключ показывается один раз при создании и перевыпуске."
            />
            <ApiAccessPanel assistant={assistant} canManage={canManage} />
          </GlassCard>
        </TabsContent>

        <TabsContent value="logs">
          <GlassCard className="p-6">
            <SectionHeading
              icon={ScrollText}
              title="Журнал запросов"
              description="Запросы и ответы по всем каналам: статус, длительность и списанная сумма."
            />
            <RequestLogsPanel workspaceId={workspaceId} assistantId={assistant.id} />
          </GlassCard>
        </TabsContent>

        <TabsContent value="test">
          <GlassCard className="p-6">
            <SectionHeading
              icon={FlaskConical}
              title="Тест-чат"
              description="Проверьте ответы без Telegram. Источники показывают, по каким фрагментам построен ответ."
            />
            <div className="space-y-5">
              <AssistantTestChat
                workspaceId={workspaceId}
                assistantId={assistant.id}
                assistantName={assistant.name}
              />
              <TelegramTestButton workspaceId={workspaceId} assistantId={assistant.id} />
            </div>
          </GlassCard>
        </TabsContent>

        <TabsContent value="reactivation">
          <GlassCard className="p-6">
            <SectionHeading
              icon={Repeat}
              title="Реактивация"
              description="Автоматическое сообщение пользователям бота, которые давно не писали."
            />
            <AssistantReactivationForm
              workspaceId={workspaceId}
              assistant={assistant}
              canManage={canManage}
            />
          </GlassCard>
        </TabsContent>

        <TabsContent value="modules">
          <GlassCard className="p-6">
            <SectionHeading
              icon={Puzzle}
              title="Модули"
              description="Модули, установленные на проект, и включение их у этого ассистента. При выключении данные модуля сохраняются."
            />
            <AssistantModulesPanel
              workspaceId={workspaceId}
              assistantId={assistant.id}
              canEdit={canManage}
              settingsComponents={MODULE_SETTINGS_SECTIONS}
            />
          </GlassCard>
        </TabsContent>

        {moduleTabs.map((tab) => (
          <TabsContent key={tab.id} value={tab.id}>
            <GlassCard className="p-6">
              <Suspense fallback={<Skeleton className="h-48 rounded-2xl" />}>
                <tab.component
                  workspaceId={workspaceId}
                  assistantId={assistant.id}
                  canEdit={canManage}
                />
              </Suspense>
            </GlassCard>
          </TabsContent>
        ))}
      </Tabs>
    </div>
  )
}
