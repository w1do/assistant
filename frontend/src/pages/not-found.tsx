import { ArrowLeft, Compass } from 'lucide-react'
import { Link } from 'react-router-dom'

import { Button } from '@/shared/ui/button'
import { GlassCard } from '@/shared/ui/glass-card'

export function NotFoundPage() {
  return (
    <div className="relative flex min-h-dvh items-center justify-center px-4 py-12">
      <div aria-hidden className="aurora-grid pointer-events-none absolute inset-0 opacity-40" />

      <GlassCard className="relative w-full max-w-md p-8 text-center">
        <span className="mx-auto flex size-14 items-center justify-center rounded-2xl border border-white/12 bg-primary/15 text-primary">
          <Compass className="size-6" aria-hidden />
        </span>
        <p className="mt-6 font-mono text-5xl font-semibold tracking-tight text-gradient">404</p>
        <h1 className="mt-3 text-xl font-semibold text-foreground">Страница не найдена</h1>
        <p className="mt-2 text-sm leading-relaxed text-muted-foreground">
          Возможно, ссылка устарела или проект был удалён. Вернитесь к списку проектов, чтобы
          продолжить работу.
        </p>
        <div className="mt-6 flex justify-center">
          <Button asChild>
            <Link to="/workspaces">
              <ArrowLeft />К проектам
            </Link>
          </Button>
        </div>
      </GlassCard>
    </div>
  )
}
