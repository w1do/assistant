import { Handle, Position, type NodeProps } from '@xyflow/react'
import { CalendarClock, Contact } from 'lucide-react'

import { cn } from '@/shared/lib/cn'

/**
 * Тип ноды модуля «Записи» в графе сценария. Ядро сохраняет его как есть
 * и рисует этой нодой — данные (title, ask_contact, success_text) принадлежат модулю.
 */
export const BOOKING_NODE_TYPE = 'booking'

/** Идентификаторы handle'ов совпадают с ядровыми: «in» сверху и «out» снизу. */
const TARGET_HANDLE = 'in'
const SOURCE_HANDLE = 'out'

const HANDLE_STYLE = {
  width: 8,
  height: 8,
  border: '1px solid rgba(9, 12, 24, 0.85)',
} as const

const HANDLE_COLOR = '#38bdf8'

const DEFAULT_TITLE = 'Записаться'
const DEFAULT_SUCCESS_TEXT = 'Почти готово! Оплатите предоплату по реквизитам и пришлите чек сюда.'

function readText(value: unknown, fallback: string): string {
  return typeof value === 'string' && value.trim() ? value.trim() : fallback
}

/** Нода «Запись» на холсте сценариев: вход сверху, выход снизу, как у ноды ответа. */
export function BookingScenarioNode({ data, selected }: NodeProps) {
  const title = readText(data.title, DEFAULT_TITLE)
  const successText = readText(data.success_text, DEFAULT_SUCCESS_TEXT)
  const askContact = data.ask_contact !== false

  return (
    <div
      className={cn(
        'relative w-64 rounded-2xl border p-3 text-left backdrop-blur-xl transition-shadow motion-reduce:transition-none',
        'shadow-[0_28px_70px_-46px_rgba(0,0,0,0.95)]',
        'border-sky-400/35 bg-sky-400/[0.07]',
        selected && 'ring-2 ring-primary/55',
      )}
    >
      <Handle
        type="target"
        position={Position.Top}
        id={TARGET_HANDLE}
        style={{ ...HANDLE_STYLE, backgroundColor: HANDLE_COLOR }}
      />

      <div className="flex items-center gap-1.5 text-[10px] font-semibold tracking-wide text-muted-foreground uppercase">
        <CalendarClock className="size-3.5" aria-hidden />
        Запись
      </div>

      <p className="mt-2 text-xs leading-relaxed font-medium break-words text-foreground">
        {title}
      </p>

      <p className="mt-1 text-[11px] leading-relaxed break-words whitespace-pre-wrap text-muted-foreground">
        {successText}
      </p>

      {askContact ? (
        <div className="mt-2.5 inline-flex items-center gap-1 rounded-full border border-white/12 bg-white/[0.05] px-2 py-0.5 text-[10px] text-muted-foreground">
          <Contact className="size-3" aria-hidden />
          Спрашиваем пожелание
        </div>
      ) : null}

      <p className="mt-2 text-[10px] text-muted-foreground">свободные слоты бота ↓</p>

      <Handle
        type="source"
        position={Position.Bottom}
        id={SOURCE_HANDLE}
        style={{ ...HANDLE_STYLE, backgroundColor: HANDLE_COLOR }}
      />
    </div>
  )
}
