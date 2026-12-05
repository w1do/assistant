import {
  Ban,
  ChevronLeft,
  ChevronRight,
  Loader2,
  RefreshCw,
  Search,
  ShieldAlert,
  Sparkles,
  TriangleAlert,
  UserRound,
  UsersRound,
  X,
} from 'lucide-react'
import { useState } from 'react'

import {
  getBotUserDisplayName,
  getBotUserInitials,
  type BotUser,
} from '@/entities/bot-user'
import { getErrorMessage } from '@/shared/api/errors'
import { useDebounce } from '@/shared/hooks/use-debounce'
import { cn } from '@/shared/lib/cn'
import { formatDaysAgo, pluralize } from '@/shared/lib/format'
import { Badge } from '@/shared/ui/badge'
import { Button } from '@/shared/ui/button'
import { EmptyState } from '@/shared/ui/empty-state'
import { Input } from '@/shared/ui/input'
import { Skeleton } from '@/shared/ui/skeleton'

import { useBotUsers, useBotUserTags } from '../hooks'
import { DEFAULT_USERS_PAGE_SIZE } from '../lib/user-filters'
import { BotUserSheet } from './bot-user-sheet'

function UserTags({ user }: { user: BotUser }) {
  const manualTags = new Set(user.tagsManual)
  const tags = Array.from(new Set([...user.tags, ...user.tagsManual]))

  if (tags.length === 0) {
    return <span className="text-xs text-muted-foreground">без тегов</span>
  }

  return (
    <div className="flex flex-wrap gap-1">
      {tags.slice(0, 3).map((tag) => {
        const isManual = manualTags.has(tag)
        return (
          <Badge
            key={tag}
            variant="outline"
            title={isManual ? 'Ручной тег' : 'Автотег'}
            className={cn(
              'rounded-full px-2 py-0.5 text-[10px]',
              isManual
                ? 'border-primary/30 bg-primary/12 text-foreground'
                : 'border-white/10 bg-white/[0.03] text-muted-foreground',
            )}
          >
            {isManual ? (
              <UserRound className="size-2.5" aria-hidden />
            ) : (
              <Sparkles className="size-2.5" aria-hidden />
            )}
            {tag}
          </Badge>
        )
      })}
      {tags.length > 3 ? (
        <Badge
          variant="outline"
          className="rounded-full border-white/10 bg-white/[0.03] px-2 py-0.5 text-[10px] text-muted-foreground"
        >
          +{tags.length - 3}
        </Badge>
      ) : null}
    </div>
  )
}

const ROW_GRID =
  'grid w-full grid-cols-1 gap-2 border-b border-white/[0.06] px-2 py-3 text-left transition-colors hover:bg-white/[0.03] md:grid-cols-[minmax(0,1.5fr)_minmax(0,1.2fr)_150px_100px_28px] md:items-center md:gap-3'

interface AssistantUsersPanelProps {
  workspaceId: string
  assistantId: string
  canManage: boolean
}

export function AssistantUsersPanel({
  workspaceId,
  assistantId,
  canManage,
}: AssistantUsersPanelProps) {
  const [tag, setTag] = useState<string | null>(null)
  const [search, setSearch] = useState('')
  const [page, setPage] = useState(1)
  const [selectedUser, setSelectedUser] = useState<BotUser | null>(null)

  const debouncedSearch = useDebounce(search, 300)
  const filters = {
    tag,
    search: debouncedSearch,
    page,
    pageSize: DEFAULT_USERS_PAGE_SIZE,
  }

  const usersQuery = useBotUsers(workspaceId, assistantId, filters, canManage)
  const tagsQuery = useBotUserTags(workspaceId, assistantId, canManage)

  if (!canManage) {
    return (
      <EmptyState
        icon={ShieldAlert}
        title="Раздел доступен администраторам"
        description="Пользователей бота и рассылки видят владелец и администратор проекта."
      />
    )
  }

  const users = usersQuery.data?.items ?? []
  const total = usersQuery.data?.total ?? 0
  const totalPages = Math.max(1, Math.ceil(total / DEFAULT_USERS_PAGE_SIZE))
  const from = total === 0 ? 0 : (page - 1) * DEFAULT_USERS_PAGE_SIZE + 1
  const to = Math.min(page * DEFAULT_USERS_PAGE_SIZE, total)
  const filtersActive = Boolean(tag) || search.trim().length > 0

  const changeTag = (nextTag: string | null) => {
    setTag(nextTag)
    setPage(1)
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-sm text-muted-foreground">
          Найдено:{' '}
          <span className="font-medium text-foreground">
            {total} {pluralize(total, 'пользователь', 'пользователя', 'пользователей')}
          </span>
        </p>
        {usersQuery.isFetching ? (
          <span className="flex items-center gap-1.5 text-xs text-muted-foreground">
            <Loader2 className="size-3.5 animate-spin" aria-hidden />
            Обновляем…
          </span>
        ) : null}
      </div>

      <div className="space-y-3">
        <div className="flex flex-wrap gap-1.5">
          <button
            type="button"
            aria-pressed={tag === null}
            onClick={() => changeTag(null)}
            className={cn(
              'rounded-full border px-2.5 py-1 text-xs transition-colors',
              tag === null
                ? 'border-primary/40 bg-primary/15 text-foreground'
                : 'border-white/10 bg-white/[0.03] text-muted-foreground hover:text-foreground',
            )}
          >
            Все
          </button>
          {(tagsQuery.data ?? []).map((tagItem) => (
            <button
              key={tagItem.tag}
              type="button"
              aria-pressed={tag === tagItem.tag}
              onClick={() => changeTag(tagItem.tag)}
              className={cn(
                'rounded-full border px-2.5 py-1 text-xs transition-colors',
                tag === tagItem.tag
                  ? 'border-primary/40 bg-primary/15 text-foreground'
                  : 'border-white/10 bg-white/[0.03] text-muted-foreground hover:text-foreground',
              )}
            >
              {tagItem.tag}
              <span className="ml-1.5 text-[10px] text-muted-foreground">{tagItem.count}</span>
            </button>
          ))}
        </div>

        <div className="relative max-w-md">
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
            placeholder="Поиск по имени, username или Telegram ID"
            aria-label="Поиск пользователей"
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
      </div>

      <div className="overflow-hidden rounded-2xl border border-white/8">
        <div className="hidden grid-cols-[minmax(0,1.5fr)_minmax(0,1.2fr)_150px_100px_28px] gap-3 border-b border-white/8 bg-white/[0.03] px-3 py-2 text-[11px] tracking-wide text-muted-foreground uppercase md:grid">
          <span>Пользователь</span>
          <span>Теги</span>
          <span>Последнее сообщение</span>
          <span>Сообщений</span>
          <span className="sr-only">Открыть</span>
        </div>

        {usersQuery.isPending ? (
          <div className="space-y-2 p-3" aria-busy="true">
            {Array.from({ length: 5 }).map((_, index) => (
              <div key={index} className="flex items-center gap-3 rounded-xl px-1 py-2">
                <Skeleton className="size-9 rounded-full" />
                <div className="flex-1 space-y-2">
                  <Skeleton className="h-3.5 w-40" />
                  <Skeleton className="h-3 w-24" />
                </div>
                <Skeleton className="h-5 w-24 rounded-full" />
              </div>
            ))}
          </div>
        ) : usersQuery.isError ? (
          <div className="p-3">
            <EmptyState
              compact
              icon={TriangleAlert}
              title="Не удалось загрузить пользователей"
              description={getErrorMessage(usersQuery.error)}
              action={
                <Button
                  size="sm"
                  variant="outline"
                  onClick={() => void usersQuery.refetch()}
                  disabled={usersQuery.isFetching}
                >
                  <RefreshCw className={usersQuery.isFetching ? 'animate-spin' : undefined} />
                  Повторить
                </Button>
              }
            />
          </div>
        ) : users.length === 0 ? (
          <div className="p-3">
            <EmptyState
              compact
              icon={filtersActive ? Search : UsersRound}
              title={filtersActive ? 'Ничего не найдено' : 'Пользователей пока нет'}
              description={
                filtersActive
                  ? 'Попробуйте изменить тег или поисковый запрос.'
                  : 'Пользователи появятся здесь после первых сообщений боту в Telegram.'
              }
              action={
                filtersActive ? (
                  <Button
                    size="sm"
                    variant="outline"
                    onClick={() => {
                      changeTag(null)
                      setSearch('')
                    }}
                  >
                    Сбросить фильтры
                  </Button>
                ) : null
              }
            />
          </div>
        ) : (
          users.map((user) => (
            <button
              key={user.id}
              type="button"
              onClick={() => setSelectedUser(user)}
              aria-label={`Открыть пользователя ${getBotUserDisplayName(user)}`}
              className={ROW_GRID}
            >
              <span className="flex min-w-0 items-center gap-2.5">
                <span className="flex size-9 shrink-0 items-center justify-center rounded-full border border-white/12 bg-white/[0.05] text-xs font-medium">
                  {getBotUserInitials(user)}
                </span>
                <span className="min-w-0">
                  <span className="block truncate text-sm font-medium text-foreground">
                    {getBotUserDisplayName(user)}
                  </span>
                  <span className="mt-0.5 flex items-center gap-1.5 text-xs text-muted-foreground">
                    {user.username ? `@${user.username}` : `ID ${user.telegramUserId}`}
                    {user.isBlocked ? (
                      <span className="inline-flex items-center gap-1 text-[10px] text-destructive">
                        <Ban className="size-2.5" aria-hidden />
                        заблокировал бота
                      </span>
                    ) : null}
                  </span>
                </span>
              </span>

              <span>
                <UserTags user={user} />
              </span>

              <span className="text-xs text-muted-foreground">
                {formatDaysAgo(user.lastMessageAt)}
              </span>

              <span className="text-xs text-muted-foreground">
                {user.messagesCount}{' '}
                {pluralize(user.messagesCount, 'сообщение', 'сообщения', 'сообщений')}
              </span>

              <span className="flex items-center justify-end">
                <ChevronRight className="size-4 text-muted-foreground" aria-hidden />
              </span>
            </button>
          ))
        )}
      </div>

      {total > 0 ? (
        <div className="flex flex-wrap items-center justify-between gap-3">
          <p className="text-xs text-muted-foreground">
            {from}–{to} из {total}
          </p>
          <div className="flex items-center gap-1">
            <Button
              type="button"
              variant="outline"
              size="icon-sm"
              aria-label="Предыдущая страница"
              disabled={page <= 1}
              onClick={() => setPage((previous) => Math.max(previous - 1, 1))}
            >
              <ChevronLeft />
            </Button>
            <span className="px-2 text-xs text-muted-foreground">
              {page} / {totalPages}
            </span>
            <Button
              type="button"
              variant="outline"
              size="icon-sm"
              aria-label="Следующая страница"
              disabled={page >= totalPages}
              onClick={() => setPage((previous) => Math.min(previous + 1, totalPages))}
            >
              <ChevronRight />
            </Button>
          </div>
        </div>
      ) : null}

      <BotUserSheet
        workspaceId={workspaceId}
        assistantId={assistantId}
        user={selectedUser}
        onOpenChange={(open) => !open && setSelectedUser(null)}
      />
    </div>
  )
}
