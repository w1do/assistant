import { Loader2, Puzzle, RefreshCw } from 'lucide-react'
import { useState } from 'react'
import { toast } from 'sonner'

import {
  hasModuleUpdate,
  moduleSourceLabels,
  moduleStatusLabels,
  type ModuleInstallStatus,
  type WorkspaceModule,
} from '@/entities/module'
import { getErrorMessage } from '@/shared/api/errors'
import { cn } from '@/shared/lib/cn'
import { Badge } from '@/shared/ui/badge'
import { Button } from '@/shared/ui/button'
import { ConfirmDialog } from '@/shared/ui/confirm-dialog'
import { EmptyState } from '@/shared/ui/empty-state'
import { FieldHint } from '@/shared/ui/field-hint'
import { GlassCard } from '@/shared/ui/glass-card'
import { Skeleton } from '@/shared/ui/skeleton'

import { useInstallModule, useUninstallModule, useWorkspaceModules } from '../hooks'

const STATUS_STYLES: Record<ModuleInstallStatus, string> = {
  installed: 'border-success/35 bg-success/12 text-success',
  installing: 'border-warning/35 bg-warning/10 text-warning',
  failed: 'border-destructive/35 bg-destructive/10 text-destructive',
  uninstalled: 'border-white/12 bg-white/[0.04] text-muted-foreground',
}

function moduleStatus(module: WorkspaceModule): ModuleInstallStatus {
  return module.installed?.status ?? 'uninstalled'
}

interface ModuleCardProps {
  module: WorkspaceModule
  canManage: boolean
  installing: boolean
  uninstalling: boolean
  onInstall: (module: WorkspaceModule) => void
  onUninstall: (module: WorkspaceModule) => void
}

function ModuleCard({
  module,
  canManage,
  installing,
  uninstalling,
  onInstall,
  onUninstall,
}: ModuleCardProps) {
  const status = moduleStatus(module)
  const canInstall = status === 'uninstalled' || status === 'failed'
  const canUninstall = status === 'installed' || status === 'failed'
  const canUpdate = hasModuleUpdate(module)
  const pending = installing || uninstalling

  return (
    <GlassCard variant="subtle" className="p-4">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="min-w-0 flex-1 space-y-2">
          <div className="flex flex-wrap items-center gap-2">
            <h3 className="text-sm font-semibold text-foreground">{module.name}</h3>
            <Badge
              variant="outline"
              className="rounded-full border-white/12 bg-white/[0.04] px-2.5 py-0.5 text-[11px] text-muted-foreground"
            >
              {moduleSourceLabels[module.source]}
            </Badge>
            <Badge
              variant="outline"
              className={cn('rounded-full border px-2.5 py-0.5 text-[11px]', STATUS_STYLES[status])}
            >
              {moduleStatusLabels[status]}
            </Badge>
          </div>

          <p className="text-xs leading-relaxed text-muted-foreground">{module.description}</p>

          <p className="text-[11px] text-muted-foreground">
            Версия в каталоге{' '}
            <span className="font-medium text-foreground">{module.availableVersion || '—'}</span> ·
            на проекте{' '}
            <span className="font-medium text-foreground">{module.installed?.version ?? '—'}</span>
          </p>

          {module.installed?.error ? (
            <p className="rounded-xl border border-destructive/30 bg-destructive/10 px-3 py-2 text-xs leading-relaxed text-foreground">
              {module.installed.error}
            </p>
          ) : null}
        </div>

        {canManage ? (
          <div className="flex flex-wrap items-center gap-2">
            {canInstall ? (
              <Button type="button" size="sm" disabled={pending} onClick={() => onInstall(module)}>
                {installing ? <Loader2 className="animate-spin" /> : null}
                {status === 'failed' ? 'Повторить установку' : 'Установить'}
              </Button>
            ) : null}

            {canUpdate ? (
              <Button
                type="button"
                size="sm"
                variant="outline"
                disabled={pending}
                onClick={() => onInstall(module)}
              >
                {installing ? <Loader2 className="animate-spin" /> : null}
                Обновить до {module.availableVersion}
              </Button>
            ) : null}

            {canUninstall ? (
              <Button
                type="button"
                size="sm"
                variant="ghost"
                className="text-muted-foreground hover:text-destructive"
                disabled={pending}
                onClick={() => onUninstall(module)}
              >
                {uninstalling ? <Loader2 className="animate-spin" /> : null}
                Удалить с проекта
              </Button>
            ) : null}
          </div>
        ) : null}
      </div>
    </GlassCard>
  )
}

interface ModulesCatalogPanelProps {
  workspaceId: string
  canManage: boolean
}

export function ModulesCatalogPanel({ workspaceId, canManage }: ModulesCatalogPanelProps) {
  const modulesQuery = useWorkspaceModules(workspaceId)
  const installMutation = useInstallModule(workspaceId)
  const uninstallMutation = useUninstallModule(workspaceId)
  const [uninstallTarget, setUninstallTarget] = useState<WorkspaceModule | null>(null)

  const handleInstall = (module: WorkspaceModule) => {
    const isUpdate = hasModuleUpdate(module)
    installMutation.mutate(
      { key: module.key, version: module.availableVersion || undefined },
      {
        onSuccess: () =>
          toast.success(isUpdate ? 'Модуль обновлён' : 'Модуль установлен', {
            description: module.name,
          }),
        onError: (error) =>
          toast.error(isUpdate ? 'Не удалось обновить модуль' : 'Не удалось установить модуль', {
            description: getErrorMessage(error),
          }),
      },
    )
  }

  const handleUninstall = () => {
    if (!uninstallTarget) {
      return
    }

    uninstallMutation.mutate(uninstallTarget.key, {
      onSuccess: () => {
        toast.success('Модуль удалён с проекта', {
          description: `${uninstallTarget.name}: данные модуля сохранены`,
        })
        setUninstallTarget(null)
      },
      onError: (error) => {
        toast.error('Не удалось удалить модуль', { description: getErrorMessage(error) })
      },
    })
  }

  if (modulesQuery.isPending) {
    return (
      <div className="space-y-3" aria-busy="true">
        <Skeleton className="h-28 rounded-3xl" />
        <Skeleton className="h-28 rounded-3xl" />
      </div>
    )
  }

  if (modulesQuery.isError) {
    return (
      <EmptyState
        icon={Puzzle}
        title="Не удалось загрузить каталог модулей"
        description={getErrorMessage(
          modulesQuery.error,
          'Каталог недоступен: проверьте настройки репозитория модулей.',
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
        title="Каталог модулей пуст"
        description="Платформа не нашла ни одного модуля в репозитории. Проверьте адрес и ключ доступа к GitLab в настройках окружения."
      />
    )
  }

  return (
    <div className="space-y-3">
      {!canManage ? (
        <FieldHint className="mt-0">
          Роль «Редактор»: каталог доступен только для просмотра — установка, обновление и удаление
          модулей скрыты.
        </FieldHint>
      ) : null}

      {modules.map((module) => (
        <ModuleCard
          key={module.key}
          module={module}
          canManage={canManage}
          installing={installMutation.isPending && installMutation.variables?.key === module.key}
          uninstalling={uninstallMutation.isPending && uninstallMutation.variables === module.key}
          onInstall={handleInstall}
          onUninstall={setUninstallTarget}
        />
      ))}

      <ConfirmDialog
        open={Boolean(uninstallTarget)}
        onOpenChange={(open) => {
          if (!open) {
            setUninstallTarget(null)
          }
        }}
        title={`Удалить модуль «${uninstallTarget?.name ?? ''}» с проекта?`}
        description="Модуль пропадёт из карточки ассистента, его разделы и ноды сценариев станут недоступны. Данные модуля сохраняются: после повторной установки настройки и записи останутся на месте."
        confirmLabel="Удалить с проекта"
        destructive
        pending={uninstallMutation.isPending}
        onConfirm={handleUninstall}
      />
    </div>
  )
}
