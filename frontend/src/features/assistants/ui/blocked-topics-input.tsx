import { Plus, X } from 'lucide-react'
import { useState } from 'react'

import { defaultBlockedTopics } from '@/entities/assistant'
import { cn } from '@/shared/lib/cn'

import { BLOCKED_TOPICS_MAX_COUNT, BLOCKED_TOPIC_MAX_LENGTH } from '../schemas'

interface BlockedTopicsInputProps {
  id?: string
  value: string[]
  onChange: (value: string[]) => void
  disabled?: boolean
  invalid?: boolean
}

function normalizeTopic(raw: string): string {
  return raw.replace(/\s+/g, ' ').trim().slice(0, BLOCKED_TOPIC_MAX_LENGTH)
}

export function BlockedTopicsInput({
  id,
  value,
  onChange,
  disabled = false,
  invalid = false,
}: BlockedTopicsInputProps) {
  const [draft, setDraft] = useState('')
  const limitReached = value.length >= BLOCKED_TOPICS_MAX_COUNT

  const commit = () => {
    const topic = normalizeTopic(draft)
    if (!topic) {
      setDraft('')
      return
    }
    if (limitReached || value.some((item) => item.toLowerCase() === topic.toLowerCase())) {
      return
    }

    onChange([...value, topic])
    setDraft('')
  }

  const remove = (topic: string) => {
    onChange(value.filter((item) => item !== topic))
  }

  return (
    <div
      className={cn(
        'flex min-h-10 w-full flex-wrap items-center gap-2 rounded-xl border border-input bg-transparent px-3 py-2 text-sm shadow-xs transition-[color,box-shadow] focus-within:border-ring focus-within:ring-[3px] focus-within:ring-ring/50 dark:bg-input/30',
        invalid && 'border-destructive ring-destructive/20',
        disabled && 'pointer-events-none opacity-50',
      )}
    >
      {value.map((topic) => (
        <span
          key={topic}
          className="inline-flex items-center gap-1 rounded-lg border border-white/12 bg-white/[0.06] px-2 py-1 text-xs"
        >
          {topic}
          <button
            type="button"
            className="text-muted-foreground transition-colors hover:text-foreground"
            onClick={() => remove(topic)}
            aria-label={`Удалить тему ${topic}`}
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
        placeholder={
          value.length === 0
            ? `Например: ${defaultBlockedTopics.slice(0, 3).join(', ')}`
            : 'Ещё тема…'
        }
        aria-invalid={invalid}
        className="min-w-40 flex-1 bg-transparent py-1 outline-none placeholder:text-muted-foreground/70"
      />
      <button
        type="button"
        onClick={commit}
        disabled={!draft.trim() || limitReached}
        className="flex size-6 items-center justify-center rounded-md border border-white/10 text-muted-foreground transition-colors hover:text-foreground disabled:opacity-40"
        aria-label="Добавить тему"
      >
        <Plus className="size-3.5" aria-hidden />
      </button>
    </div>
  )
}
