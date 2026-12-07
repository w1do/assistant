import { Loader2 } from 'lucide-react'
import { useState } from 'react'
import { toast } from 'sonner'

import type { Scenario } from '@/entities/scenario'
import { useAssistants } from '@/features/assistants/hooks'
import { Button } from '@/shared/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/shared/ui/dialog'
import { FieldHint } from '@/shared/ui/field-hint'
import { Label } from '@/shared/ui/label'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/shared/ui/select'

import { useApplyScenario } from '../hooks'
import { getScenarioErrorDescription } from '../lib/scenario-errors'

interface ApplyScenarioDialogProps {
  workspaceId: string
  scenario: Scenario
  open: boolean
  onOpenChange: (open: boolean) => void
}

/**
 * «Применить к ассистенту»: черновик становится активным у выбранного бота.
 * Публикация версии при этом не выполняется — у сценария остаётся статус черновика.
 */
export function ApplyScenarioDialog({
  workspaceId,
  scenario,
  open,
  onOpenChange,
}: ApplyScenarioDialogProps) {
  const assistantsQuery = useAssistants(workspaceId)
  const applyMutation = useApplyScenario(workspaceId, scenario.id)
  const [assistantId, setAssistantId] = useState('')

  const assistants = assistantsQuery.data ?? []
  const selectedAssistant = assistants.find((assistant) => assistant.id === assistantId) ?? null

  const handleApply = async () => {
    if (!assistantId) {
      return
    }

    try {
      await applyMutation.mutateAsync(assistantId)
      toast.success(
        selectedAssistant
          ? `Сценарий применён к ассистенту «${selectedAssistant.name}»`
          : 'Сценарий применён к ассистенту',
        { description: 'Черновик активирован без публикации новой версии' },
      )
      setAssistantId('')
      onOpenChange(false)
    } catch (error) {
      toast.error('Не удалось применить сценарий', {
        description: getScenarioErrorDescription(error),
      })
    }
  }

  return (
    <Dialog
      open={open}
      onOpenChange={(nextOpen) => {
        if (!applyMutation.isPending) {
          onOpenChange(nextOpen)
        }
      }}
    >
      <DialogContent className="sm:max-w-md">
        <DialogHeader className="gap-2">
          <DialogTitle>Применить к ассистенту</DialogTitle>
          <DialogDescription className="leading-relaxed">
            Черновик «{scenario.name}» будет активирован у выбранного бота, но начнёт отвечать
            только после публикации. Опубликованный сценарий ассистент выполняет сразу, раньше
            ответа по базе знаний.
          </DialogDescription>
        </DialogHeader>

        <div className="space-y-2">
          <Label htmlFor="scenario-apply-assistant">Ассистент</Label>
          <Select
            value={assistantId}
            onValueChange={setAssistantId}
            disabled={assistants.length === 0 || applyMutation.isPending}
          >
            <SelectTrigger id="scenario-apply-assistant" className="w-full">
              <SelectValue
                placeholder={
                  assistantsQuery.isPending
                    ? 'Загружаем ассистентов…'
                    : assistants.length > 0
                      ? 'Выберите ассистента проекта'
                      : 'В проекте нет ассистентов'
                }
              />
            </SelectTrigger>
            <SelectContent>
              {assistants.map((assistant) => (
                <SelectItem key={assistant.id} value={assistant.id}>
                  {assistant.name}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
          {assistantsQuery.isError ? (
            <FieldHint className="mt-0">
              Не удалось загрузить ассистентов. Закройте окно и попробуйте ещё раз.
            </FieldHint>
          ) : null}
        </div>

        <DialogFooter className="gap-2">
          <Button
            type="button"
            variant="ghost"
            onClick={() => onOpenChange(false)}
            disabled={applyMutation.isPending}
          >
            Отмена
          </Button>
          <Button
            type="button"
            onClick={() => void handleApply()}
            disabled={!assistantId || applyMutation.isPending}
          >
            {applyMutation.isPending ? <Loader2 className="animate-spin" /> : null}
            Применить
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
