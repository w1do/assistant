import type { ModuleScenarioNodeEditorProps } from '@/modules/registry'
import { FieldHint } from '@/shared/ui/field-hint'
import { Input } from '@/shared/ui/input'
import { Label } from '@/shared/ui/label'
import { Switch } from '@/shared/ui/switch'
import { Textarea } from '@/shared/ui/textarea'

const DEFAULT_TITLE = 'Записаться'
const DEFAULT_SUCCESS_TEXT = 'Почти готово! Оплатите предоплату по реквизитам и пришлите чек сюда.'

function readText(value: unknown, fallback: string): string {
  return typeof value === 'string' ? value : fallback
}

/** Редактор данных ноды «Запись» в панели свойств сценария. */
export function BookingNodeEditor({ data, onChange, canEdit }: ModuleScenarioNodeEditorProps) {
  const title = readText(data.title, DEFAULT_TITLE)
  const successText = readText(data.success_text, DEFAULT_SUCCESS_TEXT)
  const askContact = data.ask_contact !== false

  return (
    <div className="space-y-4">
      <div>
        <h2 className="text-sm font-semibold text-foreground">Нода записи</h2>
        <p className="mt-1 text-[11px] leading-relaxed text-muted-foreground">
          Бот предложит свободные слоты ассистента и создаст запись с предоплатой по реквизитам. Имя
          и телефон он спрашивает всегда, пожелание — по переключателю ниже.
        </p>
      </div>

      <div className="space-y-2">
        <Label htmlFor="booking-node-title">Заголовок</Label>
        <Input
          id="booking-node-title"
          value={title}
          maxLength={80}
          disabled={!canEdit}
          onChange={(event) => onChange({ title: event.target.value })}
        />
        <FieldHint className="mt-0">Первое сообщение клиенту перед выбором слота.</FieldHint>
      </div>

      <div className="space-y-2">
        <Label htmlFor="booking-node-success">Сообщение после заявки</Label>
        <Textarea
          id="booking-node-success"
          className="min-h-20"
          value={successText}
          maxLength={300}
          disabled={!canEdit}
          onChange={(event) => onChange({ success_text: event.target.value })}
        />
        <FieldHint className="mt-0">
          Что бот ответит, когда запись создана: как оплатить предоплату и куда прислать чек.
        </FieldHint>
      </div>

      <div className="flex items-start justify-between gap-3 rounded-2xl border border-white/8 bg-white/[0.03] p-3">
        <div>
          <p className="text-sm text-foreground">Спрашивать пожелание</p>
          <p className="mt-0.5 text-[11px] leading-relaxed text-muted-foreground">
            Имя и телефон бот спрашивает всегда.
          </p>
        </div>
        <Switch
          checked={askContact}
          disabled={!canEdit}
          aria-label="Спрашивать пожелание"
          onCheckedChange={(checked) => onChange({ ask_contact: checked })}
        />
      </div>
    </div>
  )
}
