import { Loader2, Plus, Save, Trash2 } from 'lucide-react'
import { useMemo, useState, type FormEvent } from 'react'
import { toast } from 'sonner'

import { getErrorMessage } from '@/shared/api/errors'
import { Button } from '@/shared/ui/button'
import { Checkbox } from '@/shared/ui/checkbox'
import { FieldHint } from '@/shared/ui/field-hint'
import { Input } from '@/shared/ui/input'
import { Label } from '@/shared/ui/label'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/shared/ui/select'
import { Textarea } from '@/shared/ui/textarea'

import { useSaveBookingSettings } from '../hooks'
import {
  hasScheduleErrors,
  listTimezones,
  MAX_PAYMENT_DETAILS_LENGTH,
  MAX_PAYMENT_HOLD_MINUTES,
  MAX_PAYMENT_RECIPIENT_LENGTH,
  MAX_RECEIPT_ATTEMPTS,
  MIN_PAYMENT_HOLD_MINUTES,
  MIN_RECEIPT_ATTEMPTS,
  validateBookingSchedule,
  type ScheduleErrors,
} from '../model/schedule'
import {
  DEFAULT_RECEIPT_ATTEMPTS,
  weekdayFullLabels,
  weekdayShortLabels,
  type BookingSettings,
} from '../model/types'

interface ScheduleFormProps {
  workspaceId: string
  assistantId: string
  canEdit: boolean
  initial: BookingSettings
}

function numberFieldValue(value: number): string {
  return Number.isFinite(value) ? String(value) : ''
}

function parseNumber(value: string): number {
  return value.trim() === '' ? Number.NaN : Number(value)
}

/** Форма графика: таймзона, шаг слота, рабочие дни, часы, перерывы, предоплата и напоминания. */
export function ScheduleForm({ workspaceId, assistantId, canEdit, initial }: ScheduleFormProps) {
  const saveMutation = useSaveBookingSettings(workspaceId, assistantId)
  const timezones = useMemo(() => listTimezones(), [])
  const [values, setValues] = useState<BookingSettings>(initial)
  const [errors, setErrors] = useState<ScheduleErrors>({})

  const update = (patch: Partial<BookingSettings>) => {
    setValues((current) => ({ ...current, ...patch }))
  }

  const toggleWorkDay = (day: number) => {
    setValues((current) => ({
      ...current,
      workDays: current.workDays.includes(day)
        ? current.workDays.filter((item) => item !== day)
        : [...current.workDays, day].sort((left, right) => left - right),
    }))
  }

  const updateBreak = (index: number, patch: { start?: string; end?: string }) => {
    setValues((current) => ({
      ...current,
      breaks: current.breaks.map((item, itemIndex) =>
        itemIndex === index ? { ...item, ...patch } : item,
      ),
    }))
  }

  const removeBreak = (index: number) => {
    setValues((current) => ({
      ...current,
      breaks: current.breaks.filter((_, itemIndex) => itemIndex !== index),
    }))
  }

  const addBreak = () => {
    setValues((current) => ({
      ...current,
      breaks: [...current.breaks, { start: current.workStart, end: current.workEnd }],
    }))
  }

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()

    const nextErrors = validateBookingSchedule(values)
    setErrors(nextErrors)
    if (hasScheduleErrors(nextErrors)) {
      return
    }

    try {
      await saveMutation.mutateAsync(values)
      toast.success('График записи сохранён', {
        description: 'Новые слоты будут создаваться по этим правилам',
      })
    } catch (error) {
      toast.error('Не удалось сохранить график', { description: getErrorMessage(error) })
    }
  }

  return (
    <form onSubmit={(event) => void handleSubmit(event)} className="space-y-5" noValidate>
      <div className="grid gap-4 sm:grid-cols-2">
        <div className="space-y-2">
          <Label htmlFor="booking-settings-timezone">Часовой пояс</Label>
          <Select
            value={values.timezone}
            disabled={!canEdit}
            onValueChange={(value) => update({ timezone: value })}
          >
            <SelectTrigger id="booking-settings-timezone" className="w-full">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {timezones.map((zone) => (
                <SelectItem key={zone} value={zone}>
                  {zone}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
          <FieldHint className="mt-0">
            Все слоты, заявки и напоминания считаются в этом поясе.
          </FieldHint>
        </div>

        <div className="space-y-2">
          <Label htmlFor="booking-settings-duration">Длительность слота, мин</Label>
          <Input
            id="booking-settings-duration"
            type="number"
            min={5}
            max={480}
            step={5}
            disabled={!canEdit}
            value={numberFieldValue(values.slotDurationMinutes)}
            aria-invalid={Boolean(errors.slotDurationMinutes)}
            onChange={(event) => update({ slotDurationMinutes: parseNumber(event.target.value) })}
          />
          {errors.slotDurationMinutes ? (
            <p className="text-xs text-destructive">{errors.slotDurationMinutes}</p>
          ) : (
            <FieldHint className="mt-0">Шаг сетки: от 5 до 480 минут.</FieldHint>
          )}
        </div>
      </div>

      <div className="space-y-2">
        <Label>Рабочие дни</Label>
        <div className="flex flex-wrap gap-3">
          {weekdayShortLabels.map((label, index) => (
            <label
              key={label}
              className="flex items-center gap-1.5 text-xs text-foreground"
              title={weekdayFullLabels[index]}
            >
              <Checkbox
                checked={values.workDays.includes(index)}
                disabled={!canEdit}
                aria-label={weekdayFullLabels[index]}
                onCheckedChange={() => toggleWorkDay(index)}
              />
              {label}
            </label>
          ))}
        </div>
        {errors.workDays ? (
          <p className="text-xs text-destructive">{errors.workDays}</p>
        ) : (
          <FieldHint className="mt-0">
            По этим дням бот предлагает клиентам свободные слоты.
          </FieldHint>
        )}
      </div>

      <div className="grid gap-4 sm:grid-cols-2">
        <div className="space-y-2">
          <Label htmlFor="booking-settings-work-start">Начало дня</Label>
          <Input
            id="booking-settings-work-start"
            type="time"
            disabled={!canEdit}
            value={values.workStart}
            aria-invalid={Boolean(errors.workEnd)}
            onChange={(event) => update({ workStart: event.target.value })}
          />
        </div>

        <div className="space-y-2">
          <Label htmlFor="booking-settings-work-end">Конец дня</Label>
          <Input
            id="booking-settings-work-end"
            type="time"
            disabled={!canEdit}
            value={values.workEnd}
            aria-invalid={Boolean(errors.workEnd)}
            onChange={(event) => update({ workEnd: event.target.value })}
          />
          {errors.workEnd ? <p className="text-xs text-destructive">{errors.workEnd}</p> : null}
        </div>
      </div>

      <div className="space-y-2">
        <div className="flex items-center justify-between gap-2">
          <Label>Перерывы</Label>
          <Button type="button" variant="outline" size="sm" disabled={!canEdit} onClick={addBreak}>
            <Plus />
            Добавить перерыв
          </Button>
        </div>

        {values.breaks.length === 0 ? (
          <p className="text-xs text-muted-foreground">
            Перерывов нет: слоты идут подряд весь рабочий день.
          </p>
        ) : (
          <ul className="space-y-2">
            {values.breaks.map((item, index) => (
              <li key={index} className="flex items-end gap-2">
                <div className="flex-1 space-y-1">
                  <Label htmlFor={`booking-break-start-${index}`} className="text-[11px]">
                    Начало перерыва {index + 1}
                  </Label>
                  <Input
                    id={`booking-break-start-${index}`}
                    type="time"
                    disabled={!canEdit}
                    value={item.start}
                    onChange={(event) => updateBreak(index, { start: event.target.value })}
                  />
                </div>
                <div className="flex-1 space-y-1">
                  <Label htmlFor={`booking-break-end-${index}`} className="text-[11px]">
                    Конец перерыва {index + 1}
                  </Label>
                  <Input
                    id={`booking-break-end-${index}`}
                    type="time"
                    disabled={!canEdit}
                    value={item.end}
                    onChange={(event) => updateBreak(index, { end: event.target.value })}
                  />
                </div>
                <Button
                  type="button"
                  variant="ghost"
                  size="icon-sm"
                  aria-label={`Удалить перерыв ${index + 1}`}
                  disabled={!canEdit}
                  onClick={() => removeBreak(index)}
                >
                  <Trash2 />
                </Button>
              </li>
            ))}
          </ul>
        )}
        {errors.breaks ? <p className="text-xs text-destructive">{errors.breaks}</p> : null}
      </div>

      <div className="space-y-2">
        <Label htmlFor="booking-settings-horizon">Горизонт записи, дней</Label>
        <Input
          id="booking-settings-horizon"
          type="number"
          min={1}
          max={62}
          disabled={!canEdit}
          value={numberFieldValue(values.horizonDays)}
          aria-invalid={Boolean(errors.horizonDays)}
          onChange={(event) => update({ horizonDays: parseNumber(event.target.value) })}
        />
        {errors.horizonDays ? (
          <p className="text-xs text-destructive">{errors.horizonDays}</p>
        ) : (
          <FieldHint className="mt-0">
            На сколько дней вперёд клиент может записаться. Не больше 62 дней.
          </FieldHint>
        )}
      </div>

      <section className="space-y-3 rounded-2xl border border-white/8 bg-white/[0.03] p-3">
        <div className="space-y-1">
          <label className="flex items-center gap-2 text-sm text-foreground">
            <Checkbox
              checked={values.prepaymentEnabled}
              disabled={!canEdit}
              aria-label="Брать предоплату по реквизитам"
              onCheckedChange={(checked) => update({ prepaymentEnabled: checked === true })}
            />
            Брать предоплату по реквизитам
          </label>
          <FieldHint className="mt-0">
            Бот пришлёт клиенту реквизиты, слот держится за ним до оплаты. Чек проверяет ИИ, и по
            нему запись переходит в «Записан».
          </FieldHint>
        </div>

        <div className="grid gap-4 sm:grid-cols-2">
          <div className="space-y-2">
            <Label htmlFor="booking-settings-prepayment-amount">Сумма предоплаты, ₽</Label>
            <Input
              id="booking-settings-prepayment-amount"
              type="number"
              min={0}
              step={1}
              disabled={!canEdit || !values.prepaymentEnabled}
              value={numberFieldValue(values.prepaymentAmount)}
              aria-invalid={Boolean(errors.prepaymentAmount)}
              onChange={(event) => update({ prepaymentAmount: parseNumber(event.target.value) })}
            />
            {errors.prepaymentAmount ? (
              <p className="text-xs text-destructive">{errors.prepaymentAmount}</p>
            ) : (
              <FieldHint className="mt-0">Целые рубли: от 1 ₽, если предоплата включена.</FieldHint>
            )}
          </div>

          <div className="space-y-2">
            <Label htmlFor="booking-settings-payment-recipient">Получатель платежа</Label>
            <Input
              id="booking-settings-payment-recipient"
              maxLength={MAX_PAYMENT_RECIPIENT_LENGTH}
              disabled={!canEdit || !values.prepaymentEnabled}
              value={values.paymentRecipient}
              placeholder="Иванова Анна Петровна"
              aria-invalid={Boolean(errors.paymentRecipient)}
              onChange={(event) => update({ paymentRecipient: event.target.value })}
            />
            {errors.paymentRecipient ? (
              <p className="text-xs text-destructive">{errors.paymentRecipient}</p>
            ) : (
              <FieldHint className="mt-0">ФИО, на которое клиент переводит деньги.</FieldHint>
            )}
          </div>
        </div>

        <div className="space-y-2">
          <Label htmlFor="booking-settings-payment-details">Реквизиты для оплаты</Label>
          <Textarea
            id="booking-settings-payment-details"
            className="min-h-20"
            maxLength={MAX_PAYMENT_DETAILS_LENGTH}
            disabled={!canEdit || !values.prepaymentEnabled}
            value={values.paymentDetails}
            placeholder="Сбербанк, телефон +7 999 000-00-00, ссылка на оплату"
            aria-invalid={Boolean(errors.paymentDetails)}
            onChange={(event) => update({ paymentDetails: event.target.value })}
          />
          {errors.paymentDetails ? (
            <p className="text-xs text-destructive">{errors.paymentDetails}</p>
          ) : (
            <FieldHint className="mt-0">
              Бот отправит этот текст клиенту как есть. Не больше {MAX_PAYMENT_DETAILS_LENGTH}{' '}
              знаков.
            </FieldHint>
          )}
        </div>

        <div className="grid gap-4 sm:grid-cols-2">
          <div className="space-y-2">
            <Label htmlFor="booking-settings-payment-hold">Срок оплаты, минут</Label>
            <Input
              id="booking-settings-payment-hold"
              type="number"
              min={MIN_PAYMENT_HOLD_MINUTES}
              max={MAX_PAYMENT_HOLD_MINUTES}
              step={5}
              disabled={!canEdit || !values.prepaymentEnabled}
              value={numberFieldValue(values.paymentHoldMinutes)}
              aria-invalid={Boolean(errors.paymentHoldMinutes)}
              onChange={(event) => update({ paymentHoldMinutes: parseNumber(event.target.value) })}
            />
            {errors.paymentHoldMinutes ? (
              <p className="text-xs text-destructive">{errors.paymentHoldMinutes}</p>
            ) : (
              <FieldHint className="mt-0">
                От {MIN_PAYMENT_HOLD_MINUTES} до {MAX_PAYMENT_HOLD_MINUTES} минут: сколько слот
                держится за клиентом.
              </FieldHint>
            )}
          </div>

          <div className="space-y-2">
            <Label htmlFor="booking-settings-receipt-attempts">Попыток с чеком</Label>
            <Input
              id="booking-settings-receipt-attempts"
              type="number"
              min={MIN_RECEIPT_ATTEMPTS}
              max={MAX_RECEIPT_ATTEMPTS}
              disabled={!canEdit || !values.prepaymentEnabled}
              value={numberFieldValue(values.receiptMaxAttempts)}
              aria-invalid={Boolean(errors.receiptMaxAttempts)}
              onChange={(event) => update({ receiptMaxAttempts: parseNumber(event.target.value) })}
            />
            {errors.receiptMaxAttempts ? (
              <p className="text-xs text-destructive">{errors.receiptMaxAttempts}</p>
            ) : (
              <FieldHint className="mt-0">
                Сколько раз клиент может прислать чек. По умолчанию {DEFAULT_RECEIPT_ATTEMPTS}.
              </FieldHint>
            )}
          </div>
        </div>
      </section>

      <div className="space-y-2 rounded-2xl border border-white/8 bg-white/[0.03] p-3">
        <label className="flex items-center gap-2 text-sm text-foreground">
          <Checkbox
            checked={values.autoReleaseEnabled}
            disabled={!canEdit}
            aria-label="Освобождать слот автоматически по окончании"
            onCheckedChange={(checked) => update({ autoReleaseEnabled: checked === true })}
          />
          Освобождать слот автоматически по окончании
        </label>
        <FieldHint className="mt-0">Закрытые вручную слоты не освобождаются.</FieldHint>
      </div>

      <div className="space-y-2 rounded-2xl border border-white/8 bg-white/[0.03] p-3">
        <label className="flex items-center gap-2 text-sm text-foreground">
          <Checkbox
            checked={values.clientReminderEnabled}
            disabled={!canEdit}
            aria-label="Напоминать клиенту о записи"
            onCheckedChange={(checked) => update({ clientReminderEnabled: checked === true })}
          />
          Напоминать клиенту о записи
        </label>

        <div className="space-y-2">
          <Label htmlFor="booking-settings-client-reminder">За сколько часов</Label>
          <Input
            id="booking-settings-client-reminder"
            type="number"
            min={1}
            max={168}
            disabled={!canEdit || !values.clientReminderEnabled}
            value={numberFieldValue(values.clientReminderHours)}
            aria-invalid={Boolean(errors.clientReminderHours)}
            onChange={(event) => update({ clientReminderHours: parseNumber(event.target.value) })}
          />
          {errors.clientReminderHours ? (
            <p className="text-xs text-destructive">{errors.clientReminderHours}</p>
          ) : null}
        </div>
      </div>

      <div className="flex flex-wrap items-center gap-3">
        <Button type="submit" disabled={!canEdit || saveMutation.isPending}>
          {saveMutation.isPending ? <Loader2 className="animate-spin" /> : <Save />}
          Сохранить график
        </Button>
        {!canEdit ? (
          <span className="text-[11px] text-muted-foreground">
            Роль «Редактор»: график доступен только для просмотра.
          </span>
        ) : null}
      </div>
    </form>
  )
}
