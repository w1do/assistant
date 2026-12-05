import { CheckCircle2, CircleAlert, Plus, X } from 'lucide-react'
import { useState } from 'react'

import { cn } from '@/shared/lib/cn'

interface AdminIdsInputProps {
  id?: string
  value: number[]
  onChange: (value: number[]) => void
  disabled?: boolean
  invalid?: boolean
}

function parseAdminIds(raw: string): number[] {
  return raw
    .split(/[\s,;]+/)
    .map((part) => Number.parseInt(part, 10))
    .filter((value) => Number.isInteger(value) && value > 0)
}

export function AdminIdsInput({
  id,
  value,
  onChange,
  disabled = false,
  invalid = false,
}: AdminIdsInputProps) {
  const [draft, setDraft] = useState('')

  const commit = () => {
    const parsed = parseAdminIds(draft)
    if (parsed.length === 0) {
      setDraft('')
      return
    }

    const next = [...value]
    for (const adminId of parsed) {
      if (!next.includes(adminId)) {
        next.push(adminId)
      }
    }
    onChange(next)
    setDraft('')
  }

  const remove = (adminId: number) => {
    onChange(value.filter((item) => item !== adminId))
  }

  return (
    <div
      className={cn(
        'flex min-h-10 w-full flex-wrap items-center gap-2 rounded-xl border border-input bg-transparent px-3 py-2 text-sm shadow-xs transition-[color,box-shadow] focus-within:border-ring focus-within:ring-[3px] focus-within:ring-ring/50 dark:bg-input/30',
        invalid && 'border-destructive ring-destructive/20',
        disabled && 'pointer-events-none opacity-50',
      )}
    >
      {value.map((adminId) => (
        <span
          key={adminId}
          className="inline-flex items-center gap-1 rounded-lg border border-white/12 bg-white/[0.06] px-2 py-1 font-mono text-xs"
        >
          {adminId}
          <button
            type="button"
            className="text-muted-foreground transition-colors hover:text-foreground"
            onClick={() => remove(adminId)}
            aria-label={`Удалить ID ${adminId}`}
          >
            <X className="size-3" aria-hidden />
          </button>
        </span>
      ))}

      <input
        id={id}
        value={draft}
        onChange={(event) => setDraft(event.target.value)}
        onKeyDown={(event) => {
          if (event.key === 'Enter' || event.key === ',' || event.key === ' ') {
            event.preventDefault()
            commit()
          }
          if (event.key === 'Backspace' && draft === '' && value.length > 0) {
            remove(value[value.length - 1] as number)
          }
        }}
        onBlur={commit}
        inputMode="numeric"
        placeholder={value.length === 0 ? 'Например, 123456789' : 'Ещё ID…'}
        aria-invalid={invalid}
        className="min-w-28 flex-1 bg-transparent py-1 outline-none placeholder:text-muted-foreground/70"
      />
      <button
        type="button"
        onClick={commit}
        disabled={!draft.trim()}
        className="flex size-6 items-center justify-center rounded-md border border-white/10 text-muted-foreground transition-colors hover:text-foreground disabled:opacity-40"
        aria-label="Добавить ID"
      >
        <Plus className="size-3.5" aria-hidden />
      </button>
    </div>
  )
}

export function AdminIdsStatus({ hasIds }: { hasIds: boolean }) {
  if (hasIds) {
    return (
      <span className="inline-flex items-center gap-1.5 text-xs text-success">
        <CheckCircle2 className="size-3.5" aria-hidden />
        Администраторы получат уведомления об эскалации
      </span>
    )
  }

  return (
    <span className="inline-flex items-center gap-1.5 text-xs text-warning">
      <CircleAlert className="size-3.5" aria-hidden />
      Без администраторов эскалация попадёт только в журнал событий
    </span>
  )
}
