import type { LucideIcon } from 'lucide-react'
import { Check, ChevronDown, MoreHorizontal, Puzzle } from 'lucide-react'

import { cn } from '@/shared/lib/cn'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '@/shared/ui/dropdown-menu'
import { TabsList, TabsTrigger } from '@/shared/ui/tabs'

export interface AssistantTabItem {
  value: string
  label: string
  icon?: LucideIcon
}

interface AssistantTabBarProps {
  value: string
  onChange: (value: string) => void
  /** Основные вкладки: всегда на виду. */
  primary: AssistantTabItem[]
  /** Служебные вкладки: меню «Ещё». */
  service: AssistantTabItem[]
  /** Вкладки включённых модулей: меню «Модули». */
  moduleTabs: AssistantTabItem[]
  /** Значение вкладки настройки модулей — пункт того же меню. */
  modulesValue: string
}

function tabButtonClass(active: boolean): string {
  return cn(
    'inline-flex flex-none items-center gap-2 rounded-xl px-3 py-2 text-sm font-medium whitespace-nowrap transition-colors',
    active ? 'bg-background text-foreground shadow-sm' : 'text-foreground/60 hover:text-foreground',
  )
}

/**
 * Полоса вкладок карточки ассистента без горизонтального скролла: основные вкладки видны,
 * вкладки модулей живут в отдельном меню «Модули», служебные — в меню «Ещё». Активная
 * вкладка из меню отражается на его кнопке, значения вкладок остаются прежними.
 */
export function AssistantTabBar({
  value,
  onChange,
  primary,
  service,
  moduleTabs,
  modulesValue,
}: AssistantTabBarProps) {
  const activeModuleTab = moduleTabs.find((tab) => tab.value === value)
  const activeServiceTab = service.find((tab) => tab.value === value)
  const modulesActive = Boolean(activeModuleTab) || value === modulesValue
  const modulesLabel = activeModuleTab
    ? `Модули: ${activeModuleTab.label}`
    : value === modulesValue
      ? 'Модули: настройка'
      : 'Модули'

  return (
    <div className="flex flex-wrap items-center gap-1 rounded-2xl border border-white/8 bg-white/[0.04] p-1.5 backdrop-blur-xl">
      <TabsList className="h-auto! flex-wrap justify-start gap-1 bg-transparent p-0 group-data-[orientation=horizontal]/tabs:h-auto">
        {primary.map((tab) => (
          <TabsTrigger
            key={tab.value}
            value={tab.value}
            className="flex-none gap-2 rounded-xl px-3 py-2"
          >
            {tab.icon ? <tab.icon className="size-4" aria-hidden /> : null}
            {tab.label}
          </TabsTrigger>
        ))}
      </TabsList>

      <span aria-hidden className="mx-1 hidden h-6 w-px bg-white/10 sm:block" />

      <DropdownMenu>
        <DropdownMenuTrigger asChild>
          <button type="button" className={tabButtonClass(modulesActive)}>
            <Puzzle className="size-4" aria-hidden />
            {modulesLabel}
            <ChevronDown className="size-3.5 opacity-60" aria-hidden />
          </button>
        </DropdownMenuTrigger>
        <DropdownMenuContent align="start" className="w-64">
          <DropdownMenuLabel>Вкладки модулей</DropdownMenuLabel>
          {moduleTabs.length > 0 ? (
            moduleTabs.map((tab) => (
              <DropdownMenuItem key={tab.value} onSelect={() => onChange(tab.value)}>
                {tab.label}
                {value === tab.value ? <Check className="ml-auto size-4" aria-hidden /> : null}
              </DropdownMenuItem>
            ))
          ) : (
            <DropdownMenuItem disabled>Модули не включены</DropdownMenuItem>
          )}
          <DropdownMenuSeparator />
          <DropdownMenuItem onSelect={() => onChange(modulesValue)}>
            Настройка модулей
            {value === modulesValue ? <Check className="ml-auto size-4" aria-hidden /> : null}
          </DropdownMenuItem>
        </DropdownMenuContent>
      </DropdownMenu>

      {service.length > 0 ? (
        <DropdownMenu>
          <DropdownMenuTrigger asChild>
            <button type="button" className={tabButtonClass(Boolean(activeServiceTab))}>
              <MoreHorizontal className="size-4" aria-hidden />
              {activeServiceTab ? `Ещё: ${activeServiceTab.label}` : 'Ещё'}
              <ChevronDown className="size-3.5 opacity-60" aria-hidden />
            </button>
          </DropdownMenuTrigger>
          <DropdownMenuContent align="start" className="w-56">
            <DropdownMenuLabel>Служебные разделы</DropdownMenuLabel>
            {service.map((tab) => (
              <DropdownMenuItem key={tab.value} onSelect={() => onChange(tab.value)}>
                {tab.label}
                {value === tab.value ? <Check className="ml-auto size-4" aria-hidden /> : null}
              </DropdownMenuItem>
            ))}
          </DropdownMenuContent>
        </DropdownMenu>
      ) : null}
    </div>
  )
}
