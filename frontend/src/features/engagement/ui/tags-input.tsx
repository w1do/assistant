import { Plus, X } from 'lucide-react'
import { useState } from 'react'

import { cn } from '@/shared/lib/cn'

import { MAX_TAG_LENGTH, MAX_MANUAL_TAGS, normalizeManualTags } from '../schemas'

interface TagsInputProps {
  id?: string
  value: string[]
  onChange: (tags: string[]) => void
  disabled?: boolean
  invalid?: boolean
}

export function TagsInput({
  id,
  value,
  onChange,
  disabled = false,
  invalid = false,
}: TagsInputProps) {
  const [draft, setDraft] = useState('')

  const commit = () => {
    const next = normalizeManualTags([...value, draft])
    setDraft('')
    if (next.join('|') !== value.join('|')) {
      onChange(next)
    }
  }

  const remove = (tag: string) => onChange(value.filter((item) => item !== tag))

  return (
    <div
      className={cn(
        'flex min-h-10 w-full flex-wrap items-center gap-2 rounded-xl border border-input bg-transparent px-3 py-2 text-sm shadow-xs transition-[color,box-shadow] focus-within:border-ring focus-within:ring-[3px] focus-within:ring-ring/50 dark:bg-input/30',
        invalid && 'border-destructive ring-destructive/20',
        disabled && 'pointer-events-none opacity-50',
      )}
    >
      {value.map((tag) => (
        <span
          key={tag}
          className="inline-flex items-center gap-1 rounded-lg border border-primary/25 bg-primary/10 px-2 py-1 text-xs text-foreground"
        >
          {tag}
          <button
            type="button"
            className="text-muted-foreground transition-colors hover:text-foreground"
            onClick={() => remove(tag)}
            aria-label={`Удалить тег ${tag}`}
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
          if (event.key === 'Enter' || event.key === ',') {
            event.preventDefault()
            commit()
          }
          if (event.key === 'Backspace' && draft === '' && value.length > 0) {
            remove(value[value.length - 1] as string)
          }
        }}
        onBlur={commit}
        placeholder={value.length === 0 ? 'Например, vip' : 'Ещё тег…'}
        maxLength={MAX_TAG_LENGTH}
        aria-label="Добавить ручной тег"
        className="min-w-28 flex-1 bg-transparent py-1 outline-none placeholder:text-muted-foreground/70"
      />

      <button
        type="button"
        onClick={commit}
        disabled={!draft.trim() || value.length >= MAX_MANUAL_TAGS}
        className="flex size-6 items-center justify-center rounded-md border border-white/10 text-muted-foreground transition-colors hover:text-foreground disabled:opacity-40"
        aria-label="Добавить тег"
      >
        <Plus className="size-3.5" aria-hidden />
      </button>
    </div>
  )
}
