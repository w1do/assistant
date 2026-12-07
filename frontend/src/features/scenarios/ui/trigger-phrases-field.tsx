import { Loader2, X } from 'lucide-react'
import { useState } from 'react'

import { MAX_SCENARIO_TRIGGERS } from '@/entities/scenario'
import { cn } from '@/shared/lib/cn'
import { Badge } from '@/shared/ui/badge'
import { FieldHint } from '@/shared/ui/field-hint'
import { Input } from '@/shared/ui/input'

import { appendTriggerPhrases } from '../lib/scenario-triggers'

interface TriggerPhrasesFieldProps {
  triggers: readonly string[]
  canEdit: boolean
  onAdd: (triggers: string[]) => boolean | Promise<boolean>
  onRemove: (triggers: string[]) => boolean | Promise<boolean>
  pending?: boolean
  hint: string
  className?: string
}

/**
 * Чипы и ввод триггерных фраз с проверками сервера. Сами фразы хранит вызывающий
 * компонент: сохранённый сценарий пишет их сразу, форма создания держит до отправки.
 */
export function TriggerPhrasesField({
  triggers,
  canEdit,
  onAdd,
  onRemove,
  pending = false,
  hint,
  className,
}: TriggerPhrasesFieldProps) {
  const [input, setInput] = useState('')
  const [error, setError] = useState<string | null>(null)
  const atLimit = triggers.length >= MAX_SCENARIO_TRIGGERS

  const commit = async (raw: string) => {
    const result = appendTriggerPhrases(triggers, raw)

    if (result.added.length === 0) {
      setError(result.error)
      if (!result.error) {
        setInput('')
      }
      return
    }

    if (await onAdd(result.triggers)) {
      setInput('')
      setError(null)
    }
  }

  const handleChange = (value: string) => {
    if (!value.includes(',')) {
      setInput(value)
      return
    }

    const chunks = value.split(',')
    const tail = chunks.pop() ?? ''
    void commit(chunks.join(','))
    setInput(tail)
  }

  const handleRemove = async (phrase: string) => {
    if (await onRemove(triggers.filter((item) => item !== phrase))) {
      setError(null)
    }
  }

  return (
    <div className={cn('space-y-2', className)}>
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-[11px] font-medium tracking-wide text-muted-foreground uppercase">
          Триггерные фразы
        </span>
        <span className="text-[11px] text-muted-foreground">
          {triggers.length} / {MAX_SCENARIO_TRIGGERS}
        </span>
        {pending ? (
          <Loader2 className="size-3.5 animate-spin text-muted-foreground" aria-hidden />
        ) : null}
      </div>

      {triggers.length > 0 ? (
        <ul className="flex flex-wrap gap-1.5" aria-label="Триггерные фразы сценария">
          {triggers.map((phrase) => (
            <li key={phrase}>
              <Badge
                variant="outline"
                className="rounded-full border-primary/30 bg-primary/[0.08] text-[11px] font-normal text-foreground"
              >
                {phrase}
                {canEdit ? (
                  <button
                    type="button"
                    aria-label={`Удалить фразу «${phrase}»`}
                    disabled={pending}
                    onClick={() => void handleRemove(phrase)}
                    className="ml-0.5 rounded-full text-muted-foreground transition-colors hover:text-destructive disabled:opacity-50"
                  >
                    <X className="size-3" aria-hidden />
                  </button>
                ) : null}
              </Badge>
            </li>
          ))}
        </ul>
      ) : (
        <p className="text-[11px] text-muted-foreground">
          Фразы не заданы — сценарий выбирается по смыслу.
        </p>
      )}

      {canEdit ? (
        <Input
          value={input}
          onChange={(event) => handleChange(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === 'Enter') {
              event.preventDefault()
              void commit(input)
            }
          }}
          placeholder={atLimit ? 'Достигнут лимит фраз' : 'Фраза и Enter'}
          aria-label="Новая триггерная фраза"
          disabled={pending || atLimit}
          autoComplete="off"
          className="h-8 text-xs"
        />
      ) : null}

      {error ? (
        <p role="alert" className="text-[11px] text-destructive">
          {error}
        </p>
      ) : null}

      <FieldHint className="mt-0">{hint}</FieldHint>
    </div>
  )
}
