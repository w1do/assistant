import type { ComponentProps } from 'react'

import { cn } from '@/shared/lib/cn'

interface GlassCardProps extends ComponentProps<'div'> {
  variant?: 'panel' | 'subtle'
  interactive?: boolean
}

export function GlassCard({
  className,
  variant = 'panel',
  interactive = false,
  ...props
}: GlassCardProps) {
  return (
    <div
      data-slot="glass-card"
      className={cn(
        'rounded-3xl',
        variant === 'panel' ? 'glass-panel' : 'glass-subtle',
        interactive && 'glass-hover',
        className,
      )}
      {...props}
    />
  )
}
