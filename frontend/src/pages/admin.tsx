import { Receipt, ShieldAlert, Ticket, UsersRound } from 'lucide-react'
import type { LucideIcon } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router-dom'

import { AdminAccountsPanel } from '@/features/admin/ui/admin-accounts-panel'
import { BillingPriceForm } from '@/features/admin/ui/billing-price-form'
import { PromoCodesPanel } from '@/features/admin/ui/promo-codes-panel'
import { useAuth } from '@/features/auth/auth-context'
import { Button } from '@/shared/ui/button'
import { EmptyState } from '@/shared/ui/empty-state'
import { GlassCard } from '@/shared/ui/glass-card'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/shared/ui/tabs'

const ADMIN_TABS = [
  { value: 'price', label: 'Цена запроса', icon: Receipt },
  { value: 'accounts', label: 'Аккаунты', icon: UsersRound },
  { value: 'promo-codes', label: 'Промокоды', icon: Ticket },
] as const

type AdminTabValue = (typeof ADMIN_TABS)[number]['value']

function SectionHeading({
  icon: Icon,
  title,
  description,
}: {
  icon: LucideIcon
  title: string
  description: string
}) {
  return (
    <div className="mb-5 flex items-start gap-3">
      <span className="flex size-9 shrink-0 items-center justify-center rounded-xl border border-white/10 bg-white/[0.04] text-primary">
        <Icon className="size-4" aria-hidden />
      </span>
      <div>
        <h2 className="text-sm font-semibold text-foreground">{title}</h2>
        <p className="mt-1 text-xs leading-relaxed text-muted-foreground">{description}</p>
      </div>
    </div>
  )
}

function AdminContent() {
  const [tab, setTab] = useState<AdminTabValue>('price')

  return (
    <div className="space-y-7">
      <div>
        <p className="text-xs text-muted-foreground">Платформа</p>
        <h1 className="mt-2 text-2xl font-semibold tracking-tight text-foreground">
          Админ-панель
        </h1>
        <p className="mt-1 text-sm text-muted-foreground">
          Цена запроса, балансы аккаунтов и промокоды. Изменения применяются без деплоя.
        </p>
      </div>

      <Tabs
        value={tab}
        onValueChange={(value) => setTab(value as AdminTabValue)}
        className="space-y-5"
      >
        <TabsList className="h-auto w-full flex-wrap justify-start gap-1 rounded-2xl border border-white/8 bg-white/[0.04] p-1.5 backdrop-blur-xl sm:w-fit">
          {ADMIN_TABS.map((item) => (
            <TabsTrigger
              key={item.value}
              value={item.value}
              className="flex-none gap-2 rounded-xl px-3 py-2"
            >
              <item.icon className="size-4" aria-hidden />
              {item.label}
            </TabsTrigger>
          ))}
        </TabsList>

        <TabsContent value="price">
          <GlassCard className="p-6">
            <SectionHeading
              icon={Receipt}
              title="Стоимость запроса"
              description="Единая цена успешного ответа ассистента для всех каналов и аккаунтов. Скидка по промокоду применяется поверх неё."
            />
            <BillingPriceForm />
          </GlassCard>
        </TabsContent>

        <TabsContent value="accounts">
          <GlassCard className="p-6">
            <SectionHeading
              icon={UsersRound}
              title="Аккаунты"
              description="Проекты платформы с балансом и владельцем. Пополнение вручную — с бонусным промокодом или без."
            />
            <AdminAccountsPanel />
          </GlassCard>
        </TabsContent>

        <TabsContent value="promo-codes">
          <GlassCard className="p-6">
            <SectionHeading
              icon={Ticket}
              title="Промокоды"
              description="Бонус к пополнению добавляет процент к сумме, скидка уменьшает стоимость запроса на срок действия."
            />
            <PromoCodesPanel />
          </GlassCard>
        </TabsContent>
      </Tabs>
    </div>
  )
}

export function AdminPage() {
  const { user } = useAuth()

  if (!user?.isSuperadmin) {
    return (
      <EmptyState
        icon={ShieldAlert}
        title="Доступ только суперадминистратору"
        description="Админ-панель платформы открыта пользователям с правами суперадминистратора."
        action={
          <Button asChild variant="outline">
            <Link to="/workspaces">К проектам</Link>
          </Button>
        }
      />
    )
  }

  return <AdminContent />
}
