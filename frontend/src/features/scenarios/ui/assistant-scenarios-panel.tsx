import { ArrowRight, GripVertical, Plus, RefreshCw, TriangleAlert, Workflow } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { toast } from 'sonner'

import { scenarioStatusLabels } from '@/entities/scenario'
import { getErrorMessage } from '@/shared/api/errors'
import { cn } from '@/shared/lib/cn'
import { formatDate } from '@/shared/lib/format'
import { Badge } from '@/shared/ui/badge'
import { Button } from '@/shared/ui/button'
import { EmptyState } from '@/shared/ui/empty-state'
import { FieldHint } from '@/shared/ui/field-hint'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/shared/ui/select'
import { Skeleton } from '@/shared/ui/skeleton'
import { Switch } from '@/shared/ui/switch'

import {
  useActivateScenario,
  useAssistantScenarios,
  useReorderScenarios,
  useScenarios,
  useSetScenarioEnabled,
} from '../hooks'

interface AssistantScenariosPanelProps {
  workspaceId: string
  assistantId: string
  canManage: boolean
}

export function AssistantScenariosPanel({
  workspaceId,
  assistantId,
  canManage,
}: AssistantScenariosPanelProps) {
  const activationsQuery = useAssistantScenarios(workspaceId, assistantId)
  const scenariosQuery = useScenarios(workspaceId)
  const activateScenario = useActivateScenario(workspaceId, assistantId)
  const setEnabled = useSetScenarioEnabled(workspaceId, assistantId)
  const reorderScenarios = useReorderScenarios(workspaceId, assistantId)

  const [selectedScenarioId, setSelectedScenarioId] = useState('')
  const [draggedId, setDraggedId] = useState<string | null>(null)
  const [overId, setOverId] = useState<string | null>(null)

  const activations = activationsQuery.data ?? []
  const activatedIds = new Set(activations.map((activation) => activation.scenarioId))
  const availableScenarios = (scenariosQuery.data ?? []).filter(
    (scenario) => scenario.status === 'published' && !activatedIds.has(scenario.id),
  )

  const handleActivate = async () => {
    if (!selectedScenarioId) {
      return
    }

    try {
      await activateScenario.mutateAsync(selectedScenarioId)
      toast.success('Сценарий активирован у бота')
      setSelectedScenarioId('')
    } catch (error) {
      toast.error('Не удалось активировать сценарий', { description: getErrorMessage(error) })
    }
  }

  const handleToggle = async (scenarioId: string, enabled: boolean) => {
    try {
      await setEnabled.mutateAsync({ scenarioId, enabled })
    } catch (error) {
      toast.error('Не удалось переключить сценарий', { description: getErrorMessage(error) })
    }
  }

  const handleDrop = async (targetId: string) => {
    const sourceId = draggedId
    setDraggedId(null)
    setOverId(null)

    if (!sourceId || sourceId === targetId) {
      return
    }

    const order = activations.map((activation) => activation.scenarioId)
    const from = order.indexOf(sourceId)
    const to = order.indexOf(targetId)
    if (from < 0 || to < 0) {
      return
    }

    const nextOrder = [...order]
    nextOrder.splice(from, 1)
    nextOrder.splice(to, 0, sourceId)

    try {
      await reorderScenarios.mutateAsync(nextOrder)
      toast.success('Порядок приоритета сохранён')
    } catch (error) {
      toast.error('Не удалось сохранить порядок', { description: getErrorMessage(error) })
    }
  }

  if (activationsQuery.isPending) {
    return (
      <div className="space-y-3" aria-busy="true">
        {Array.from({ length: 2 }).map((_, index) => (
          <div key={index} className="glass-subtle flex items-center gap-3 rounded-2xl p-3">
            <Skeleton className="size-6 rounded-full" />
            <div className="flex-1 space-y-2">
              <Skeleton className="h-3.5 w-40" />
              <Skeleton className="h-3 w-24" />
            </div>
          </div>
        ))}
      </div>
    )
  }

  if (activationsQuery.isError) {
    return (
      <EmptyState
        icon={TriangleAlert}
        title="Не удалось загрузить сценарии бота"
        description={getErrorMessage(activationsQuery.error)}
        action={
          <Button
            variant="outline"
            onClick={() => void activationsQuery.refetch()}
            disabled={activationsQuery.isFetching}
          >
            <RefreshCw className={activationsQuery.isFetching ? 'animate-spin' : undefined} />
            Повторить
          </Button>
        }
      />
    )
  }

  return (
    <div className="space-y-5">
      {activations.length === 0 ? (
        <EmptyState
          icon={Workflow}
          title="Сценарии не активированы"
          description="Пока ни один сценарий не включён у этого бота — он отвечает по базе знаний, как прежде."
          action={
            <Button asChild variant="outline">
              <Link to={`/workspaces/${workspaceId}?tab=scenarios`}>
                Открыть конструктор
                <ArrowRight />
              </Link>
            </Button>
          }
        />
      ) : (
        <ul className="space-y-2.5">
          {activations.map((activation, index) => (
            <li
              key={activation.id}
              onDragOver={(event) => {
                if (!canManage || !draggedId) {
                  return
                }
                event.preventDefault()
                setOverId(activation.scenarioId)
              }}
              onDrop={(event) => {
                if (!canManage) {
                  return
                }
                event.preventDefault()
                void handleDrop(activation.scenarioId)
              }}
              className={cn(
                'glass-subtle flex flex-wrap items-center gap-3 rounded-2xl p-3',
                overId === activation.scenarioId &&
                  draggedId !== activation.scenarioId &&
                  'border-primary/45 bg-primary/[0.06]',
                draggedId === activation.scenarioId && 'opacity-60',
              )}
            >
              {canManage ? (
                <span
                  draggable
                  onDragStart={() => setDraggedId(activation.scenarioId)}
                  onDragEnd={() => {
                    setDraggedId(null)
                    setOverId(null)
                  }}
                  className="cursor-grab text-muted-foreground active:cursor-grabbing"
                  aria-hidden
                >
                  <GripVertical className="size-4" />
                </span>
              ) : null}

              <span className="flex size-6 shrink-0 items-center justify-center rounded-full border border-white/12 bg-white/[0.04] text-[11px] text-muted-foreground">
                {index + 1}
              </span>

              <div className="min-w-0 flex-1">
                <div className="flex flex-wrap items-center gap-2">
                  <p className="truncate text-sm font-medium text-foreground">
                    {activation.scenarioName}
                  </p>
                  <Badge
                    variant="outline"
                    className={
                      activation.scenarioStatus === 'published'
                        ? 'rounded-full border-success/35 bg-success/12 text-[11px] text-success'
                        : 'rounded-full border-white/12 bg-white/[0.04] text-[11px] text-muted-foreground'
                    }
                  >
                    {scenarioStatusLabels[activation.scenarioStatus]}
                  </Badge>
                  {!activation.isEnabled ? (
                    <span className="text-[11px] text-warning">выключен</span>
                  ) : null}
                </div>
                <p className="mt-0.5 text-[11px] text-muted-foreground">
                  Приоритет {index + 1} из {activations.length} · активирован{' '}
                  {formatDate(activation.createdAt)}
                </p>
              </div>

              <div className="flex items-center gap-2">
                <Switch
                  checked={activation.isEnabled}
                  disabled={!canManage || setEnabled.isPending}
                  aria-label={`Включить сценарий «${activation.scenarioName}» у бота`}
                  onCheckedChange={(checked) => void handleToggle(activation.scenarioId, checked)}
                />
                <Button asChild variant="ghost" size="sm">
                  <Link
                    to={`/workspaces/${workspaceId}/scenarios/${activation.scenarioId}`}
                    aria-label={`Открыть холст сценария ${activation.scenarioName}`}
                  >
                    Холст
                    <ArrowRight />
                  </Link>
                </Button>
              </div>
            </li>
          ))}
        </ul>
      )}

      {canManage ? (
        <div className="space-y-2">
          <div className="flex flex-wrap items-end gap-2">
            <div className="w-full sm:w-72">
              <Select
                value={selectedScenarioId}
                onValueChange={setSelectedScenarioId}
                disabled={availableScenarios.length === 0}
              >
                <SelectTrigger id="assistant-scenario-to-activate" className="w-full">
                  <SelectValue
                    placeholder={
                      availableScenarios.length > 0
                        ? 'Выберите опубликованный сценарий'
                        : 'Нет опубликованных сценариев'
                    }
                  />
                </SelectTrigger>
                <SelectContent>
                  {availableScenarios.map((scenario) => (
                    <SelectItem key={scenario.id} value={scenario.id}>
                      {scenario.name}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
            <Button
              type="button"
              variant="outline"
              onClick={() => void handleActivate()}
              disabled={!selectedScenarioId || activateScenario.isPending}
            >
              <Plus />
              Активировать
            </Button>
          </div>
          <FieldHint className="mt-0">
            Перетащите сценарий за ручку слева, чтобы изменить порядок: бот выбирает сценарий с
            наивысшим приоритетом.
          </FieldHint>
        </div>
      ) : (
        <FieldHint className="mt-0">
          Ваша роль — «Редактор»: активация и порядок сценариев доступны владельцу и администратору.
        </FieldHint>
      )}
    </div>
  )
}
