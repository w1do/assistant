import { toast } from 'sonner'

import type { Scenario } from '@/entities/scenario'

import { useUpdateScenarioTriggers } from '../hooks'
import { getScenarioErrorDescription } from '../lib/scenario-errors'
import { TriggerPhrasesField } from './trigger-phrases-field'

interface ScenarioTriggersEditorProps {
  workspaceId: string
  scenario: Scenario
  canManage: boolean
  className?: string
}

/**
 * Фразы, по которым бот выбирает сценарий до обращения к модели.
 * Фраза добавляется по Enter или запятой, сохранение — сразу через PATCH сценария.
 */
export function ScenarioTriggersEditor({
  workspaceId,
  scenario,
  canManage,
  className,
}: ScenarioTriggersEditorProps) {
  const updateMutation = useUpdateScenarioTriggers(workspaceId, scenario.id)

  const canEdit = canManage && !scenario.isReadOnly

  const persist = async (triggers: string[]): Promise<boolean> => {
    try {
      await updateMutation.mutateAsync(triggers)
      return true
    } catch (cause) {
      toast.error('Не удалось сохранить триггерные фразы', {
        description: getScenarioErrorDescription(cause),
      })
      return false
    }
  }

  return (
    <TriggerPhrasesField
      triggers={scenario.triggers}
      canEdit={canEdit}
      onAdd={persist}
      onRemove={persist}
      pending={updateMutation.isPending}
      hint="По этим словам и фразам бот запускает сценарий без обращения к модели; если список пуст, сценарий выбирается по смыслу."
      className={className}
    />
  )
}
