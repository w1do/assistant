import { CircleAlert, Info } from 'lucide-react'
import type { ReactNode } from 'react'

import { cn } from '@/shared/lib/cn'

interface FieldHintProps {
  children: ReactNode
  tone?: 'muted' | 'error'
  className?: string
}

export function FieldHint({ children, tone = 'muted', className }: FieldHintProps) {
  const Icon = tone === 'error' ? CircleAlert : Info

  return (
    <p
      data-slot="field-hint"
      className={cn(
        'mt-1.5 flex items-start gap-1.5 text-xs leading-relaxed',
        tone === 'error' ? 'text-destructive' : 'text-muted-foreground',
        className,
      )}
    >
      <Icon className="mt-0.5 size-3.5 shrink-0" aria-hidden />
      <span>{children}</span>
    </p>
  )
}
