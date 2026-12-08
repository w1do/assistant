import { CalendarClock, RefreshCw, Settings2, TriangleAlert } from 'lucide-react'
import { useEffect } from 'react'
import { Link, useParams, useSearchParams } from 'react-router-dom'

import { useAssistants } from '@/features/assistants/hooks'
import { useAssistantsWithModule } from '@/features/modules/hooks'
import { useWorkspace } from '@/features/workspaces/hooks'
import { getErrorMessage } from '@/shared/api/errors'
import { cn } from '@/shared/lib/cn'
import { Button } from '@/shared/ui/button'
import { EmptyState } from '@/shared/ui/empty-state'
import { GlassCard } from '@/shared/ui/glass-card'
import { Skeleton } from '@/shared/ui/skeleton'

import { BOOKING_MODULE_KEY } from '../model/types'
import { pickAssistantId, readStoredAssistantId, storeAssistantId } from '../model/selection'
import { BookingTab } from './booking-tab'

/**
 * Страница «Записи» уровня проекта: календарь недели выбранного ассистента. Тумблер
 * модуля живёт у ассистента, поэтому список — только ассистенты с включёнными «Записями».
 */
export function BookingWorkspacePage() {
  const { workspaceId } = useParams<{ workspaceId: string }>()

  if (!workspaceId) {
    return (
      <EmptyState
        icon={TriangleAlert}
        title="Проект не выбран"
        description="В адресе страницы отсутствует идентификатор проекта."
        action={
          <Button asChild variant="outline">
            <Link to="/workspaces">Все проекты</Link>
          </Button>
        }
      />
    )
  }

  return <BookingWorkspacePageContent workspaceId={workspaceId} />
}

function BookingWorkspacePageContent({ workspaceId }: { workspaceId: string }) {
  const [searchParams, setSearchParams] = useSearchParams()
  const workspaceQuery = useWorkspace(workspaceId)
  const assistantsQuery = useAssistants(workspaceId)
  const assistants = assistantsQuery.data ?? []
  const enabledAssistants = useAssistantsWithModule(
    workspaceId,
    BOOKING_MODULE_KEY,
    assistants.map((assistant) => assistant.id),
  )

  const available = assistants.filter((assistant) =>
    enabledAssistants.assistantIds.includes(assistant.id),
  )
  const selectedId = pickAssistantId(
    available.map((assistant) => assistant.id),
    [searchParams.get('assistant'), readStoredAssistantId(workspaceId)],
  )
  const canEdit = workspaceQuery.data ? workspaceQuery.data.role !== 'editor' : false
  const isLoading = assistantsQuery.isPending || enabledAssistants.isPending

  // Выбор живёт в адресе и в памяти браузера: ссылкой можно поделиться с коллегой.
  useEffect(() => {
    if (!selectedId) {
      return
    }

    storeAssistantId(workspaceId, selectedId)
    if (searchParams.get('assistant') === selectedId) {
      return
    }

    const nextParams = new URLSearchParams(searchParams)
    nextParams.set('assistant', selectedId)
    setSearchParams(nextParams, { replace: true })
  }, [searchParams, selectedId, setSearchParams, workspaceId])

  const handleSelect = (assistantId: string) => {
    if (assistantId === selectedId) {
      return
    }

    storeAssistantId(workspaceId, assistantId)
    const nextParams = new URLSearchParams(searchParams)
    nextParams.set('assistant', assistantId)
    setSearchParams(nextParams, { replace: true })
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-foreground">Записи</h1>
          <p className="mt-1 text-sm text-muted-foreground">
            Календарь недели, слоты и заявки на запись выбранного ассистента проекта.
          </p>
        </div>

        {selectedId ? (
          <Button asChild variant="outline" size="sm">
            <Link to={`/workspaces/${workspaceId}/assistants/${selectedId}?tab=modules`}>
              <Settings2 />
              Настройки графика
            </Link>
          </Button>
        ) : null}
      </div>

      {assistantsQuery.isError ? (
        <EmptyState
          icon={TriangleAlert}
          title="Не удалось загрузить ассистентов"
          description={getErrorMessage(
            assistantsQuery.error,
            'Список ассистентов проекта недоступен: обновите страницу.',
          )}
          action={
            <Button
              variant="outline"
              onClick={() => void assistantsQuery.refetch()}
              disabled={assistantsQuery.isFetching}
            >
              <RefreshCw className={assistantsQuery.isFetching ? 'animate-spin' : undefined} />
              Повторить
            </Button>
          }
        />
      ) : isLoading ? (
        <div className="space-y-4" aria-busy="true">
          <Skeleton className="h-12 rounded-2xl" />
          <Skeleton className="h-64 rounded-3xl" />
        </div>
      ) : available.length === 0 ? (
        <EmptyState
          icon={CalendarClock}
          title="Календарь пока некому открыть"
          description="Модуль «Записи» не включён ни у одного ассистента проекта. Включите тумблер на вкладке «Модули» в карточке ассистента — и его календарь появится здесь."
          action={
            <Button asChild variant="outline">
              <Link to={`/workspaces/${workspaceId}?tab=assistants`}>Открыть ассистентов</Link>
            </Button>
          }
        />
      ) : selectedId ? (
        <>
          <div className="flex flex-wrap items-center gap-2 rounded-2xl border border-white/8 bg-white/[0.04] p-1.5 backdrop-blur-xl">
            <span className="px-2 text-[11px] tracking-[0.18em] text-muted-foreground/70 uppercase">
              Ассистент
            </span>
            {available.map((assistant) => {
              const active = assistant.id === selectedId

              return (
                <button
                  key={assistant.id}
                  type="button"
                  aria-pressed={active}
                  onClick={() => handleSelect(assistant.id)}
                  className={cn(
                    'inline-flex items-center gap-2 rounded-xl px-3 py-2 text-sm font-medium whitespace-nowrap transition-colors',
                    active
                      ? 'bg-background text-foreground shadow-sm'
                      : 'text-foreground/60 hover:bg-white/[0.04] hover:text-foreground',
                  )}
                >
                  {assistant.name}
                </button>
              )
            })}
          </div>

          <GlassCard className="p-6">
            <BookingTab
              key={selectedId}
              workspaceId={workspaceId}
              assistantId={selectedId}
              canEdit={canEdit}
            />
          </GlassCard>
        </>
      ) : null}
    </div>
  )
}
