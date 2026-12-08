import { Loader2, Plus } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { toast } from 'sonner'

import { getErrorMessage } from '@/shared/api/errors'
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
import { Input } from '@/shared/ui/input'
import { Label } from '@/shared/ui/label'

import { useCreateSlot } from '../hooks'
import { addMinutes, fromDateTimeInZone } from '../model/week'

interface AddSlotDialogProps {
  open: boolean
  onOpenChange: (open: boolean) => void
  workspaceId: string
  assistantId: string
  timezone: string
  /** Предзаполненные дата и время: из ячейки календаря или начала рабочего дня. */
  date: string
  time: string
  durationMinutes: number
}

export function AddSlotDialog({
  open,
  onOpenChange,
  workspaceId,
  assistantId,
  timezone,
  date,
  time,
  durationMinutes,
}: AddSlotDialogProps) {
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="glass-panel gap-5 border-white/12 sm:max-w-md">
        {/* Содержимое монтируется заново при каждом открытии: поля стартуют с переданных значений. */}
        <AddSlotForm
          workspaceId={workspaceId}
          assistantId={assistantId}
          timezone={timezone}
          date={date}
          time={time}
          durationMinutes={durationMinutes}
          onDone={() => onOpenChange(false)}
        />
      </DialogContent>
    </Dialog>
  )
}

interface AddSlotFormProps extends Omit<AddSlotDialogProps, 'open' | 'onOpenChange'> {
  onDone: () => void
}

function AddSlotForm({
  workspaceId,
  assistantId,
  timezone,
  date,
  time,
  durationMinutes,
  onDone,
}: AddSlotFormProps) {
  const createMutation = useCreateSlot(workspaceId, assistantId)
  const [startsOn, setStartsOn] = useState(date)
  const [startsAt, setStartsAt] = useState(time)
  const [duration, setDuration] = useState(String(durationMinutes))
  const [error, setError] = useState<string | null>(null)

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()

    const parsedDuration = Number(duration)
    if (!startsOn || !startsAt) {
      setError('Укажите дату и время слота')
      return
    }

    if (!Number.isFinite(parsedDuration) || parsedDuration < 5 || parsedDuration > 480) {
      setError('Длительность — от 5 до 480 минут')
      return
    }

    setError(null)
    const startsOnUtc = fromDateTimeInZone(startsOn, startsAt, timezone)

    try {
      await createMutation.mutateAsync({
        startsAt: startsOnUtc.toISOString(),
        endsAt: addMinutes(startsOnUtc, parsedDuration).toISOString(),
      })
      toast.success('Слот добавлен', { description: `Часовой пояс: ${timezone}` })
      onDone()
    } catch (mutationError) {
      toast.error('Не удалось добавить слот', {
        description: getErrorMessage(mutationError),
      })
    }
  }

  return (
    <form onSubmit={(event) => void handleSubmit(event)} className="space-y-4" noValidate>
      <DialogHeader className="gap-2">
        <DialogTitle>Новый слот</DialogTitle>
        <DialogDescription className="leading-relaxed">
          Время указывается в часовом поясе ассистента: {timezone}. Слот вне сетки расписания
          доступен для записи так же, как обычный.
        </DialogDescription>
      </DialogHeader>

      <div className="space-y-2">
        <Label htmlFor="booking-slot-date">Дата</Label>
        <Input
          id="booking-slot-date"
          type="date"
          value={startsOn}
          onChange={(event) => setStartsOn(event.target.value)}
        />
      </div>

      <div className="flex flex-wrap gap-3">
        <div className="min-w-32 flex-1 space-y-2">
          <Label htmlFor="booking-slot-time">Начало</Label>
          <Input
            id="booking-slot-time"
            type="time"
            value={startsAt}
            onChange={(event) => setStartsAt(event.target.value)}
          />
        </div>
        <div className="min-w-32 flex-1 space-y-2">
          <Label htmlFor="booking-slot-duration">Длительность, мин</Label>
          <Input
            id="booking-slot-duration"
            type="number"
            min={5}
            max={480}
            step={5}
            value={duration}
            aria-invalid={Boolean(error)}
            onChange={(event) => setDuration(event.target.value)}
          />
        </div>
      </div>

      {error ? (
        <FieldHint tone="error" className="mt-0">
          {error}
        </FieldHint>
      ) : (
        <FieldHint className="mt-0">
          Длительность по умолчанию берётся из графика и меняется только для этого слота.
        </FieldHint>
      )}

      <DialogFooter className="gap-2">
        <Button type="button" variant="ghost" onClick={onDone} disabled={createMutation.isPending}>
          Отмена
        </Button>
        <Button type="submit" disabled={createMutation.isPending}>
          {createMutation.isPending ? <Loader2 className="animate-spin" /> : <Plus />}
          Добавить слот
        </Button>
      </DialogFooter>
    </form>
  )
}
