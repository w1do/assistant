import type { ReactNode } from 'react'

import { Brand } from '@/shared/ui/brand'
import { PulseBorder } from '@/shared/ui/pulse-border'

interface AuthLayoutProps {
  title: string
  description: string
  children: ReactNode
}

export function AuthLayout({ title, description, children }: AuthLayoutProps) {
  return (
    <div className="relative flex min-h-dvh flex-col items-center justify-center px-4 py-12">
      <div aria-hidden className="aurora-grid pointer-events-none absolute inset-0 opacity-40" />

      <div className="relative w-full max-w-md">
        <div className="mb-8 flex flex-col items-center text-center">
          <Brand />
          <h1 className="mt-7 text-2xl font-semibold tracking-tight text-foreground sm:text-3xl">
            {title}
          </h1>
          <p className="mt-2 max-w-sm text-sm leading-relaxed text-muted-foreground">
            {description}
          </p>
        </div>

        <PulseBorder
          radius={28}
          color="#8b7cff"
          speed={7}
          intensity={0.85}
          className="shadow-[0_50px_140px_-50px_rgba(139,124,255,0.55)]"
        >
          <div className="p-6 sm:p-8">{children}</div>
        </PulseBorder>

        <p className="mt-6 text-center text-xs text-muted-foreground">
          Безопасный вход · сессия хранится в защищённых cookie
        </p>
      </div>
    </div>
  )
}
