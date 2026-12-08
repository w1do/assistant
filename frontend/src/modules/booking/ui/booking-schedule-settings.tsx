import { CalendarClock, RefreshCw } from 'lucide-react'

import type { ModuleAssistantSettingsProps } from '@/modules/registry'
import { getErrorMessage } from '@/shared/api/errors'
import { Button } from '@/shared/ui/button'
import { EmptyState } from '@/shared/ui/empty-state'
import { Skeleton } from '@/shared/ui/skeleton'

import { useBookingSettings } from '../hooks'
import { ScheduleForm } from './schedule-form'

/**
 * Секция настроек модуля «Записи» во вкладке «Модули»: график берётся и сохраняется
 * эндпоинтами модуля, generic settings и onSave каркаса не используются.
 */
export function BookingScheduleSettings({
  workspaceId,
  assistantId,
  canEdit,
}: ModuleAssistantSettingsProps) {
  const settingsQuery = useBookingSettings(workspaceId, assistantId)

  if (settingsQuery.isPending) {
    return (
      <div className="space-y-2" aria-busy="true">
        <Skeleton className="h-3 w-40" />
        <Skeleton className="h-24 rounded-2xl" />
      </div>
    )
  }

  if (settingsQuery.isError || !settingsQuery.data) {
    return (
      <EmptyState
        compact
        icon={CalendarClock}
        title="Не удалось загрузить график записи"
        description={getErrorMessage(
          settingsQuery.error,
          'Настройки модуля недоступны: проверьте, что модуль включён у ассистента.',
        )}
        action={
          <Button
            variant="outline"
            size="sm"
            onClick={() => void settingsQuery.refetch()}
            disabled={settingsQuery.isFetching}
          >
            <RefreshCw className={settingsQuery.isFetching ? 'animate-spin' : undefined} />
            Повторить
          </Button>
        }
      />
    )
  }

  return (
    <div className="space-y-3">
      <div>
        <h3 className="text-sm font-semibold text-foreground">График записи</h3>
        <p className="mt-1 text-xs leading-relaxed text-muted-foreground">
          Рабочие дни и часы, шаг слота, перерывы, горизонт записи и напоминания. По этим правилам
          строятся слоты календаря и работает запись через бота.
        </p>
      </div>

      <ScheduleForm
        key={settingsQuery.dataUpdatedAt}
        workspaceId={workspaceId}
        assistantId={assistantId}
        canEdit={canEdit}
        initial={settingsQuery.data}
      />
    </div>
  )
}
