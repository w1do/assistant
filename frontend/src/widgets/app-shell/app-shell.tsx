import { useState } from 'react'
import { matchPath, Outlet, useLocation } from 'react-router-dom'

import { EmailVerificationBanner } from '@/features/auth/ui/email-verification-banner'
import { cn } from '@/shared/lib/cn'
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from '@/shared/ui/sheet'

import { AppSidebar } from './app-sidebar'
import { AppTopbar } from './app-topbar'
import { useSidebarCollapsed } from './use-sidebar-collapsed'

/** Конструктор сценария забирает всю ширину и высоту рабочей области. */
const FULL_BLEED_ROUTE = '/workspaces/:workspaceId/scenarios/:scenarioId'

export function AppShell() {
  const [mobileNavOpen, setMobileNavOpen] = useState(false)
  const location = useLocation()
  const { collapsed, toggle } = useSidebarCollapsed()
  const isFullBleed = matchPath({ path: FULL_BLEED_ROUTE, end: true }, location.pathname) !== null

  return (
    <div className="relative min-h-dvh">
      <div aria-hidden className="aurora-grid pointer-events-none fixed inset-0 opacity-30" />

      <aside
        id="app-sidebar"
        className={cn(
          'fixed inset-y-0 left-0 z-40 hidden w-72 border-r border-white/8 bg-background/35 backdrop-blur-2xl lg:block',
          collapsed && 'lg:hidden',
        )}
      >
        <AppSidebar />
      </aside>

      <Sheet open={mobileNavOpen} onOpenChange={setMobileNavOpen}>
        <SheetContent
          side="left"
          className="w-80 max-w-[86vw] gap-0 border-white/10 bg-background/85 p-0 backdrop-blur-2xl"
        >
          <SheetHeader className="sr-only">
            <SheetTitle>Навигация</SheetTitle>
            <SheetDescription>Проекты и разделы платформы</SheetDescription>
          </SheetHeader>
          <AppSidebar onNavigate={() => setMobileNavOpen(false)} />
        </SheetContent>
      </Sheet>

      <div className={cn('flex min-h-dvh flex-col', !collapsed && 'lg:pl-72')}>
        <AppTopbar
          onOpenSidebar={() => setMobileNavOpen(true)}
          sidebarCollapsed={collapsed}
          onToggleSidebar={toggle}
        />
        <main
          className={cn(
            'relative flex-1',
            isFullBleed
              ? 'flex min-h-0 flex-col px-2 py-2 sm:px-3 lg:px-4 lg:py-3'
              : 'mx-auto w-full max-w-6xl px-4 py-8 sm:px-6 md:px-8 lg:py-10',
          )}
        >
          <EmailVerificationBanner />
          <Outlet />
        </main>
      </div>
    </div>
  )
}
