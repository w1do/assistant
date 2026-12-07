import {
  ChevronLeft,
  ChevronRight,
  Loader2,
  RefreshCw,
  Search,
  TriangleAlert,
  UsersRound,
  Wallet,
  X,
} from 'lucide-react'
import { useState } from 'react'

import type { AdminAccount } from '@/entities/billing'
import { getErrorMessage } from '@/shared/api/errors'
import { useDebounce } from '@/shared/hooks/use-debounce'
import { formatDate } from '@/shared/lib/format'
import { formatMoney } from '@/shared/lib/money'
import { Button } from '@/shared/ui/button'
import { EmptyState } from '@/shared/ui/empty-state'
import { Input } from '@/shared/ui/input'
import { Skeleton } from '@/shared/ui/skeleton'

import { useAdminAccounts } from '../hooks'
import { TopUpBalanceDialog } from './top-up-balance-dialog'

const ACCOUNTS_PAGE_SIZE = 20

export function AdminAccountsPanel() {
  const [search, setSearch] = useState('')
  const [page, setPage] = useState(1)
  const [topUpTarget, setTopUpTarget] = useState<AdminAccount | null>(null)

  const debouncedSearch = useDebounce(search, 300)
  const accountsQuery = useAdminAccounts(debouncedSearch, page, ACCOUNTS_PAGE_SIZE)

  const accounts = accountsQuery.data ?? []
  const hasNextPage = accounts.length === ACCOUNTS_PAGE_SIZE

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="relative w-full max-w-md">
          <Search
            className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted-foreground"
            aria-hidden
          />
          <Input
            value={search}
            onChange={(event) => {
              setSearch(event.target.value)
              setPage(1)
            }}
            placeholder="Название, слаг или email владельца"
            aria-label="Поиск аккаунтов"
            className="pr-9 pl-9"
          />
          {search ? (
            <button
              type="button"
              onClick={() => {
                setSearch('')
                setPage(1)
              }}
              aria-label="Очистить поиск"
              className="absolute top-1/2 right-2.5 -translate-y-1/2 text-muted-foreground transition-colors hover:text-foreground"
            >
              <X className="size-3.5" aria-hidden />
            </button>
          ) : null}
        </div>

        {accountsQuery.isFetching ? (
          <span className="flex items-center gap-1.5 text-xs text-muted-foreground">
            <Loader2 className="size-3.5 animate-spin" aria-hidden />
            Обновляем…
          </span>
        ) : null}
      </div>

      <div className="overflow-hidden rounded-2xl border border-white/8">
        <div className="hidden grid-cols-[minmax(0,1.2fr)_minmax(0,1fr)_140px_130px_auto] gap-3 border-b border-white/8 bg-white/[0.03] px-3 py-2 text-[11px] tracking-wide text-muted-foreground uppercase md:grid">
          <span>Аккаунт</span>
          <span>Владелец</span>
          <span>Баланс</span>
          <span>Создан</span>
          <span className="sr-only">Действия</span>
        </div>

        {accountsQuery.isPending ? (
          <div className="space-y-2 p-3" aria-busy="true">
            {Array.from({ length: 4 }).map((_, index) => (
              <div key={index} className="flex items-center gap-3 px-1 py-2">
                <div className="flex-1 space-y-2">
                  <Skeleton className="h-3.5 w-44" />
                  <Skeleton className="h-3 w-24" />
                </div>
                <Skeleton className="h-3.5 w-20" />
              </div>
            ))}
          </div>
        ) : accountsQuery.isError ? (
          <div className="p-3">
            <EmptyState
              compact
              icon={TriangleAlert}
              title="Не удалось загрузить аккаунты"
              description={getErrorMessage(accountsQuery.error)}
              action={
                <Button
                  size="sm"
                  variant="outline"
                  onClick={() => void accountsQuery.refetch()}
                  disabled={accountsQuery.isFetching}
                >
                  <RefreshCw className={accountsQuery.isFetching ? 'animate-spin' : undefined} />
                  Повторить
                </Button>
              }
            />
          </div>
        ) : accounts.length === 0 ? (
          <div className="p-3">
            <EmptyState
              compact
              icon={UsersRound}
              title={debouncedSearch ? 'Ничего не найдено' : 'Аккаунтов пока нет'}
              description={
                debouncedSearch
                  ? 'Проверьте написание названия, слага или email.'
                  : 'Здесь появятся проекты, созданные на платформе.'
              }
            />
          </div>
        ) : (
          accounts.map((account) => (
            <div
              key={account.workspaceId}
              className="grid w-full grid-cols-1 gap-2 border-b border-white/[0.06] px-3 py-3 last:border-0 hover:bg-white/[0.03] md:grid-cols-[minmax(0,1.2fr)_minmax(0,1fr)_140px_130px_auto] md:items-center md:gap-3"
            >
              <div className="min-w-0">
                <p className="truncate text-sm text-foreground">{account.name}</p>
                <p className="font-mono text-[11px] text-muted-foreground">/{account.slug}</p>
              </div>

              <p className="truncate text-xs text-muted-foreground">{account.ownerEmail}</p>

              <p className="text-sm font-medium text-foreground">
                {formatMoney(account.balanceMinor)}
              </p>

              <p className="text-xs text-muted-foreground">{formatDate(account.createdAt)}</p>

              <div className="flex justify-start md:justify-end">
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  onClick={() => setTopUpTarget(account)}
                >
                  <Wallet />
                  Начислить
                </Button>
              </div>
            </div>
          ))
        )}
      </div>

      {accounts.length > 0 || page > 1 ? (
        <div className="flex items-center justify-between gap-3">
          <span className="text-xs text-muted-foreground">Страница {page}</span>
          <div className="flex items-center gap-2">
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => setPage((current) => Math.max(1, current - 1))}
              disabled={page === 1 || accountsQuery.isFetching}
              aria-label="Предыдущая страница аккаунтов"
            >
              <ChevronLeft />
              Назад
            </Button>
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => setPage((current) => current + 1)}
              disabled={!hasNextPage || accountsQuery.isFetching}
              aria-label="Следующая страница аккаунтов"
            >
              Дальше
              <ChevronRight />
            </Button>
          </div>
        </div>
      ) : null}

      <TopUpBalanceDialog account={topUpTarget} onClose={() => setTopUpTarget(null)} />
    </div>
  )
}
