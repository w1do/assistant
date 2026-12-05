import {
  Bot,
  Clock3,
  FileText,
  Loader2,
  MessageSquare,
  RefreshCw,
  Save,
  Sparkles,
  TriangleAlert,
  UserRound,
} from 'lucide-react'
import { useState } from 'react'
import { toast } from 'sonner'

import {
  getBotUserDisplayName,
  getBotUserInitials,
  type BotMessageRole,
  type BotUser,
  type BotUserMessage,
} from '@/entities/bot-user'
import { getErrorMessage } from '@/shared/api/errors'
import { formatDateTime, formatDaysAgo } from '@/shared/lib/format'
import { Badge } from '@/shared/ui/badge'
import { Button } from '@/shared/ui/button'
import { EmptyState } from '@/shared/ui/empty-state'
import { FieldHint } from '@/shared/ui/field-hint'
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from '@/shared/ui/sheet'
import { Skeleton } from '@/shared/ui/skeleton'

import { useBotUser, useBotUserMessages, useUpdateBotUserTags } from '../hooks'
import { normalizeManualTags } from '../schemas'
import { TagsInput } from './tags-input'

const ROLE_LABELS: Record<BotMessageRole, string> = {
  user: 'Пользователь',
  assistant: 'Ассистент',
  system: 'Система',
}

function MessageSources({ message }: { message: BotUserMessage }) {
  if (message.sources.length === 0) {
    return null
  }

  return (
    <div className="mt-2 flex flex-wrap gap-1.5">
      {message.sources.map((source, index) => (
        <span
          key={`${source.filename}-${index}`}
          className="inline-flex items-center gap-1 rounded-md border border-white/10 bg-white/[0.03] px-1.5 py-0.5 text-[10px] text-muted-foreground"
        >
          <FileText className="size-2.5" aria-hidden />
          {source.filename}
          {source.page ? ` · стр. ${source.page}` : ''}
          {source.score !== null ? ` · ${source.score.toFixed(2)}` : ''}
        </span>
      ))}
    </div>
  )
}

function UserMessages({
  workspaceId,
  assistantId,
  userId,
}: {
  workspaceId: string
  assistantId: string
  userId: string
}) {
  const messagesQuery = useBotUserMessages(workspaceId, assistantId, userId)

  if (messagesQuery.isPending) {
    return (
      <div className="space-y-3" aria-busy="true">
        {Array.from({ length: 3 }).map((_, index) => (
          <div key={index} className="space-y-2 rounded-2xl border border-white/8 p-3">
            <Skeleton className="h-3 w-24" />
            <Skeleton className="h-4 w-full" />
            <Skeleton className="h-4 w-2/3" />
          </div>
        ))}
      </div>
    )
  }

  if (messagesQuery.isError) {
    return (
      <EmptyState
        compact
        icon={TriangleAlert}
        title="Не удалось загрузить историю"
        description={getErrorMessage(messagesQuery.error)}
        action={
          <Button
            size="sm"
            variant="outline"
            onClick={() => void messagesQuery.refetch()}
            disabled={messagesQuery.isFetching}
          >
            <RefreshCw className={messagesQuery.isFetching ? 'animate-spin' : undefined} />
            Повторить
          </Button>
        }
      />
    )
  }

  if (!messagesQuery.data || messagesQuery.data.length === 0) {
    return (
      <EmptyState
        compact
        icon={MessageSquare}
        title="История пуста"
        description="Пользователь ещё не писал боту или сообщения не сохранились."
      />
    )
  }

  return (
    <ul className="space-y-3">
      {messagesQuery.data.map((message) => (
        <li
          key={message.id}
          className={
            message.role === 'user'
              ? 'rounded-2xl border border-primary/25 bg-primary/10 p-3'
              : 'rounded-2xl border border-white/8 bg-white/[0.025] p-3'
          }
        >
          <div className="flex flex-wrap items-center gap-2 text-[11px] text-muted-foreground">
            <span className="inline-flex items-center gap-1 font-medium text-foreground/80">
              {message.role === 'user' ? (
                <UserRound className="size-3" aria-hidden />
              ) : (
                <Bot className="size-3" aria-hidden />
              )}
              {ROLE_LABELS[message.role]}
            </span>
            <span className="inline-flex items-center gap-1">
              <Clock3 className="size-3" aria-hidden />
              {formatDateTime(message.createdAt)}
            </span>
            {message.isFallback ? (
              <Badge
                variant="outline"
                className="rounded-full border-warning/30 bg-warning/10 px-1.5 py-0 text-[10px] text-warning"
              >
                fallback
              </Badge>
            ) : null}
            {message.isEscalation ? (
              <Badge
                variant="outline"
                className="rounded-full border-sky-400/30 bg-sky-400/10 px-1.5 py-0 text-[10px] text-sky-200"
              >
                эскалация
              </Badge>
            ) : null}
          </div>
          <p className="mt-1.5 whitespace-pre-wrap text-sm leading-relaxed text-foreground">
            {message.content}
          </p>
          <MessageSources message={message} />
        </li>
      ))}
    </ul>
  )
}

function UserSheetBody({
  workspaceId,
  assistantId,
  user,
}: {
  workspaceId: string
  assistantId: string
  user: BotUser
}) {
  const [manualTags, setManualTags] = useState(user.tagsManual)
  const updateTags = useUpdateBotUserTags(workspaceId, assistantId)
  const name = getBotUserDisplayName(user)

  const normalized = normalizeManualTags(manualTags)
  const tagsChanged =
    normalized.join('|') !== normalizeManualTags(user.tagsManual).join('|')

  const handleSave = async () => {
    try {
      await updateTags.mutateAsync({ userId: user.id, tags: normalized })
      setManualTags(normalized)
      toast.success('Теги сохранены', { description: name })
    } catch (error) {
      toast.error('Не удалось сохранить теги', { description: getErrorMessage(error) })
    }
  }

  return (
    <div className="flex h-full flex-col">
      <SheetHeader className="border-b border-white/8 p-5 pr-12">
        <div className="flex items-center gap-3">
          <span className="flex size-11 shrink-0 items-center justify-center rounded-2xl border border-white/12 bg-linear-to-br from-primary/35 to-sky-400/15 text-sm font-semibold">
            {getBotUserInitials(user)}
          </span>
          <div className="min-w-0">
            <SheetTitle className="truncate text-lg">{name}</SheetTitle>
            <SheetDescription className="mt-1 truncate text-xs">
              {user.username ? `@${user.username}` : 'без username'} · Telegram ID{' '}
              {user.telegramUserId}
            </SheetDescription>
          </div>
          {user.isBlocked ? (
            <Badge
              variant="outline"
              className="ml-auto shrink-0 rounded-full border-destructive/30 bg-destructive/10 text-[11px] text-destructive"
            >
              заблокировал бота
            </Badge>
          ) : null}
        </div>
      </SheetHeader>

      <div className="min-h-0 flex-1 space-y-6 overflow-y-auto p-5">
        <div className="grid gap-2 rounded-2xl border border-white/8 bg-white/[0.025] p-3 text-xs text-muted-foreground sm:grid-cols-2">
          <p>
            Первое появление: <span className="text-foreground">{formatDateTime(user.firstSeenAt)}</span>
          </p>
          <p>
            Последнее сообщение: <span className="text-foreground">{formatDaysAgo(user.lastMessageAt)}</span>
          </p>
          <p>
            Сообщений: <span className="text-foreground">{user.messagesCount}</span>
          </p>
          <p>
            Язык: <span className="text-foreground">{user.languageCode ?? '—'}</span>
          </p>
        </div>

        <section className="space-y-3">
          <h3 className="flex items-center gap-2 text-sm font-semibold text-foreground">
            <Sparkles className="size-4 text-primary" aria-hidden />
            Теги
          </h3>

          <div>
            <p className="mb-1.5 text-[11px] tracking-wide text-muted-foreground uppercase">
              Автотеги
            </p>
            {user.tags.length > 0 ? (
              <div className="flex flex-wrap gap-1.5">
                {user.tags.map((tag) => (
                  <Badge
                    key={tag}
                    variant="outline"
                    className="rounded-full border-white/10 bg-white/[0.03] px-2 py-0.5 text-[11px] text-muted-foreground"
                    title="Автоматический тег"
                  >
                    <Sparkles className="size-2.5" aria-hidden />
                    {tag}
                  </Badge>
                ))}
              </div>
            ) : (
              <p className="text-xs text-muted-foreground">Автотегов пока нет</p>
            )}
          </div>

          <div className="space-y-2">
            <p className="text-[11px] tracking-wide text-muted-foreground uppercase">
              Ручные теги
            </p>
            <TagsInput value={manualTags} onChange={setManualTags} />
            <FieldHint className="mt-0">
              Ручные теги используются в фильтрах и рассылках. Введите тег и нажмите Enter.
            </FieldHint>
          </div>

          <div className="flex items-center gap-3">
            <Button
              size="sm"
              onClick={() => void handleSave()}
              disabled={!tagsChanged || updateTags.isPending}
            >
              {updateTags.isPending ? <Loader2 className="animate-spin" /> : <Save />}
              Сохранить теги
            </Button>
            {tagsChanged ? (
              <span className="text-xs text-muted-foreground">Есть несохранённые изменения</span>
            ) : null}
          </div>
        </section>

        <section className="space-y-3 border-t border-white/8 pt-5">
          <div className="flex items-center justify-between">
            <h3 className="flex items-center gap-2 text-sm font-semibold text-foreground">
              <MessageSquare className="size-4 text-primary" aria-hidden />
              История диалога
            </h3>
            <span className="text-xs text-muted-foreground">последние 50</span>
          </div>
          <UserMessages
            workspaceId={workspaceId}
            assistantId={assistantId}
            userId={user.id}
          />
        </section>
      </div>
    </div>
  )
}

interface BotUserSheetProps {
  workspaceId: string
  assistantId: string
  user: BotUser | null
  onOpenChange: (open: boolean) => void
}

export function BotUserSheet({
  workspaceId,
  assistantId,
  user,
  onOpenChange,
}: BotUserSheetProps) {
  const detailQuery = useBotUser(workspaceId, assistantId, user?.id ?? null)
  const current = detailQuery.data ?? user

  return (
    <Sheet open={Boolean(user)} onOpenChange={onOpenChange}>
      <SheetContent
        side="right"
        className="w-full gap-0 border-white/10 bg-background/90 p-0 backdrop-blur-2xl sm:max-w-xl"
      >
        {current ? (
          <UserSheetBody
            key={current.id}
            workspaceId={workspaceId}
            assistantId={assistantId}
            user={current}
          />
        ) : (
          <SheetHeader>
            <SheetTitle>Пользователь</SheetTitle>
            <SheetDescription>Данные загружаются</SheetDescription>
          </SheetHeader>
        )}
      </SheetContent>
    </Sheet>
  )
}
