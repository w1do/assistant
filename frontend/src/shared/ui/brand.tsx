import { Sparkles } from 'lucide-react'

import { cn } from '@/shared/lib/cn'

export function Brand({ className }: { className?: string }) {
  return (
    <div className={cn('flex items-center gap-3', className)}>
      <span className="relative flex size-10 items-center justify-center rounded-2xl border border-white/15 bg-linear-to-br from-primary/50 via-primary/20 to-sky-400/20 shadow-[0_12px_30px_-12px_rgba(124,108,255,0.7),inset_0_1px_0_rgba(255,255,255,0.2)]">
        <Sparkles className="size-5 text-foreground" aria-hidden />
      </span>
      <div className="leading-tight">
        <p className="text-sm font-semibold tracking-wide text-foreground">AI Ассистенты</p>
        <p className="text-[11px] tracking-[0.16em] text-muted-foreground uppercase">
          Панель управления
        </p>
      </div>
    </div>
  )
}
