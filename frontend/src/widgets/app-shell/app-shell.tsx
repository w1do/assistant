import { useState } from 'react'
import { Outlet } from 'react-router-dom'

import { EmailVerificationBanner } from '@/features/auth/ui/email-verification-banner'
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from '@/shared/ui/sheet'

import { AppSidebar } from './app-sidebar'
import { AppTopbar } from './app-topbar'

export function AppShell() {
  const [mobileNavOpen, setMobileNavOpen] = useState(false)

  return (
    <div className="relative min-h-dvh">
      <div aria-hidden className="aurora-grid pointer-events-none fixed inset-0 opacity-30" />

      <aside className="fixed inset-y-0 left-0 z-40 hidden w-72 border-r border-white/8 bg-background/35 backdrop-blur-2xl md:block">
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

      <div className="flex min-h-dvh flex-col md:pl-72">
        <AppTopbar onOpenSidebar={() => setMobileNavOpen(true)} />
        <main className="relative mx-auto w-full max-w-6xl flex-1 px-4 py-8 sm:px-6 md:px-8 lg:py-10">
          <EmailVerificationBanner />
          <Outlet />
        </main>
      </div>
    </div>
  )
}
