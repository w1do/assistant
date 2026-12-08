import { Puzzle, RefreshCw } from 'lucide-react'
import { Suspense, type ComponentType } from 'react'
import { Link } from 'react-router-dom'
import { toast } from 'sonner'

import type { AssistantModule } from '@/entities/module'
import type { ModuleAssistantSettingsProps } from '@/modules/registry'
import { getErrorMessage } from '@/shared/api/errors'
import { Button } from '@/shared/ui/button'
import { EmptyState } from '@/shared/ui/empty-state'
import { GlassCard } from '@/shared/ui/glass-card'
import { Skeleton } from '@/shared/ui/skeleton'
import { Switch } from '@/shared/ui/switch'

import { useAssistantModules, useUpdateAssistantModule } from '../hooks'

interface AssistantModulesPanelProps {
  workspaceId: string
  assistantId: string
  canEdit: boolean
  /** Секции настроек модулей из фронтенд-реестра: ключ модуля → компонент. */
  settingsComponents?: Readonly<Record<string, ComponentType<ModuleAssistantSettingsProps>>>
}

export function AssistantModulesPanel({
  workspaceId,
  assistantId,
  canEdit,
  settingsComponents = {},
}: AssistantModulesPanelProps) {
  const modulesQuery = useAssistantModules(workspaceId, assistantId)
  const updateMutation = useUpdateAssistantModule(workspaceId, assistantId)

  const handleToggle = (module: AssistantModule, enabled: boolean) => {
    updateMutation.mutate(
      { key: module.key, enabled },
      {
        onSuccess: () =>
          toast.success(
            enabled ? `Модуль «${module.name}» включён` : `Модуль «${module.name}» выключен`,
            {
              description: enabled
                ? 'Появились его вкладки и ноды сценариев'
                : 'Данные модуля сохранены',
            },
          ),
        onError: (error) =>
          toast.error('Не удалось переключить модуль', { description: getErrorMessage(error) }),
      },
    )
  }

  const handleSaveSettings = (module: AssistantModule, settings: Record<string, unknown>) =>
    updateMutation.mutateAsync({ key: module.key, enabled: module.enabled, settings }).then(() => {
      toast.success('Настройки модуля сохранены', { description: module.name })
    })

  if (modulesQuery.isPending) {
    return (
      <div className="space-y-3" aria-busy="true">
        <Skeleton className="h-20 rounded-2xl" />
        <Skeleton className="h-20 rounded-2xl" />
      </div>
    )
  }

  if (modulesQuery.isError) {
    return (
      <EmptyState
        icon={Puzzle}
        title="Не удалось загрузить модули ассистента"
        description={getErrorMessage(
          modulesQuery.error,
          'Список модулей недоступен: обновите страницу и попробуйте ещё раз.',
        )}
        action={
          <Button
            variant="outline"
            onClick={() => void modulesQuery.refetch()}
            disabled={modulesQuery.isFetching}
          >
            <RefreshCw className={modulesQuery.isFetching ? 'animate-spin' : undefined} />
            Повторить
          </Button>
        }
      />
    )
  }

  const modules = modulesQuery.data ?? []

  if (modules.length === 0) {
    return (
      <EmptyState
        icon={Puzzle}
        title="В проект не установлено ни одного модуля"
        description="Модули устанавливаются на проект в каталоге. После установки их можно включить здесь для этого ассистента."
        action={
          <Button asChild variant="outline">
            <Link to={`/workspaces/${workspaceId}/modules`}>Открыть каталог модулей</Link>
          </Button>
        }
      />
    )
  }

  return (
    <div className="space-y-4">
      <p className="text-xs leading-relaxed text-muted-foreground">
        Включённый модуль работает у этого ассистента: отвечает в боте, добавляет свои вкладки и
        ноды сценариев. При выключении данные модуля сохраняются.
      </p>

      <div className="space-y-3">
        {modules.map((module) => {
          const SettingsSection = settingsComponents[module.key]
          const isSaving = updateMutation.isPending && updateMutation.variables?.key === module.key

          return (
            <GlassCard key={module.key} variant="subtle" className="p-4">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div className="min-w-0">
                  <p className="text-sm font-medium text-foreground">{module.name}</p>
                  <p className="mt-0.5 font-mono text-[11px] text-muted-foreground">{module.key}</p>
                </div>

                <label className="flex items-center gap-2 text-xs text-muted-foreground">
                  {module.enabled ? 'Включён' : 'Выключен'}
                  <Switch
                    checked={module.enabled}
                    disabled={!canEdit || isSaving}
                    aria-label={`Включить модуль «${module.name}»`}
                    onCheckedChange={(checked) => handleToggle(module, checked)}
                  />
                </label>
              </div>

              {SettingsSection ? (
                <div className="mt-4 border-t border-white/8 pt-4">
                  <Suspense fallback={<Skeleton className="h-24 rounded-2xl" />}>
                    <SettingsSection
                      workspaceId={workspaceId}
                      assistantId={assistantId}
                      settings={module.settings}
                      canEdit={canEdit}
                      onSave={(settings) => handleSaveSettings(module, settings)}
                    />
                  </Suspense>
                </div>
              ) : null}
            </GlassCard>
          )
        })}
      </div>

      <p className="text-[11px] leading-relaxed text-muted-foreground">
        Выключение не удаляет данные: записи, слоты и настройки модуля остаются в проекте и вернутся
        при повторном включении.
      </p>
    </div>
  )
}
