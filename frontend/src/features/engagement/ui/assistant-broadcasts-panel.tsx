import { zodResolver } from '@hookform/resolvers/zod'
import {
  Ban,
  Loader2,
  Megaphone,
  RefreshCw,
  Send,
  TriangleAlert,
  UsersRound,
} from 'lucide-react'
import { useState } from 'react'
import { Controller, useForm, useWatch } from 'react-hook-form'
import { toast } from 'sonner'

import {
  broadcastProgress,
  broadcastStatusLabels,
  isBroadcastActive,
  type Broadcast,
  type BroadcastStatus,
} from '@/entities/broadcast'
import { getErrorMessage } from '@/shared/api/errors'
import { cn } from '@/shared/lib/cn'
import { formatDateTime, pluralize } from '@/shared/lib/format'
import { Badge } from '@/shared/ui/badge'
import { Button } from '@/shared/ui/button'
import { ConfirmDialog } from '@/shared/ui/confirm-dialog'
import { EmptyState } from '@/shared/ui/empty-state'
import { FieldHint } from '@/shared/ui/field-hint'
import { Label } from '@/shared/ui/label'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/shared/ui/select'
import { Skeleton } from '@/shared/ui/skeleton'
import { Textarea } from '@/shared/ui/textarea'

import {
  useBotUsers,
  useBotUserTags,
  useBroadcasts,
  useCancelBroadcast,
  useCreateBroadcast,
} from '../hooks'
import { BROADCAST_MAX_LENGTH, broadcastSchema, type BroadcastValues } from '../schemas'

const ALL_TAGS = '__all__'

const STATUS_STYLES: Record<BroadcastStatus, string> = {
  draft: 'border-white/12 bg-white/[0.04] text-muted-foreground',
  queued: 'border-sky-400/30 bg-sky-400/10 text-sky-200',
  sending: 'border-primary/35 bg-primary/12 text-foreground',
  done: 'border-success/35 bg-success/10 text-success',
  failed: 'border-destructive/35 bg-destructive/10 text-destructive',
  cancelled: 'border-white/12 bg-white/[0.03] text-muted-foreground',
}

function RecipientsText({ count }: { count: number }) {
  return (
    <span>
      {count} {pluralize(count, 'получатель', 'получателя', 'получателей')}
    </span>
  )
}

interface AssistantBroadcastsPanelProps {
  workspaceId: string
  assistantId: string
  canManage: boolean
}

export function AssistantBroadcastsPanel({
  workspaceId,
  assistantId,
  canManage,
}: AssistantBroadcastsPanelProps) {
  const broadcastsQuery = useBroadcasts(workspaceId, assistantId, canManage)
  const tagsQuery = useBotUserTags(workspaceId, assistantId, canManage)
  const totalUsersQuery = useBotUsers(
    workspaceId,
    assistantId,
    { tag: null, search: '', page: 1, pageSize: 1 },
    canManage,
  )
  const createBroadcast = useCreateBroadcast(workspaceId, assistantId)
  const cancelBroadcast = useCancelBroadcast(workspaceId, assistantId)

  const [confirmOpen, setConfirmOpen] = useState(false)
  const [cancelTarget, setCancelTarget] = useState<Broadcast | null>(null)

  const form = useForm<BroadcastValues>({
    resolver: zodResolver(broadcastSchema),
    defaultValues: { tag: null, text: '' },
  })

  const selectedTag = useWatch({ control: form.control, name: 'tag' })
  const text = useWatch({ control: form.control, name: 'text' }) ?? ''

  if (!canManage) {
    return (
      <EmptyState
        icon={Ban}
        title="Раздел доступен администраторам"
        description="Запускать рассылки могут владелец и администратор проекта."
      />
    )
  }

  const tagCount = selectedTag
    ? (tagsQuery.data?.find((item) => item.tag === selectedTag)?.count ?? 0)
    : (totalUsersQuery.data?.total ?? 0)

  const handleCreate = async () => {
    const values = form.getValues()
    try {
      await createBroadcast.mutateAsync({
        tag: values.tag,
        text: values.text.trim(),
      })
      toast.success('Рассылка запущена', {
        description: values.tag ? `Сегмент: ${values.tag}` : 'Все пользователи',
      })
      setConfirmOpen(false)
      form.reset({ tag: values.tag, text: '' })
    } catch (error) {
      setConfirmOpen(false)
      toast.error('Не удалось запустить рассылку', {
        description: getErrorMessage(error),
      })
    }
  }

  const handleCancel = async () => {
    if (!cancelTarget) return

    try {
      await cancelBroadcast.mutateAsync(cancelTarget.id)
      toast.success('Рассылка отменена')
      setCancelTarget(null)
    } catch (error) {
      toast.error('Не удалось отменить рассылку', {
        description: getErrorMessage(error),
      })
    }
  }

  return (
    <div className="space-y-6">
      <form
        onSubmit={form.handleSubmit(() => setConfirmOpen(true))}
        className="space-y-5 rounded-2xl border border-white/10 bg-white/[0.025] p-4"
        noValidate
      >
        <div className="grid gap-4 sm:grid-cols-[minmax(0,1fr)_220px]">
          <div className="space-y-2">
            <Label htmlFor="broadcast-segment">Сегмент</Label>
            <Controller
              control={form.control}
              name="tag"
              render={({ field }) => (
                <Select
                  value={field.value ?? ALL_TAGS}
                  onValueChange={(value) =>
                    field.onChange(value === ALL_TAGS ? null : value)
                  }
                >
                  <SelectTrigger id="broadcast-segment" className="w-full">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value={ALL_TAGS}>
                      Все пользователи ({totalUsersQuery.data?.total ?? 0})
                    </SelectItem>
                    {(tagsQuery.data ?? []).map((tag) => (
                      <SelectItem key={tag.tag} value={tag.tag}>
                        {tag.tag} ({tag.count})
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              )}
            />
            <FieldHint className="mt-0">
              Теги объединяют автотеги и ручные теги администратора.
            </FieldHint>
          </div>

          <div className="space-y-2">
            <p className="text-xs tracking-wide text-muted-foreground uppercase">Получатели</p>
            <div className="flex h-9 items-center gap-2 rounded-xl border border-white/10 bg-white/[0.03] px-3 text-sm">
              <UsersRound className="size-4 text-primary" aria-hidden />
              <RecipientsText count={tagCount} />
            </div>
          </div>
        </div>

        <div className="space-y-2">
          <div className="flex items-center justify-between">
            <Label htmlFor="broadcast-text">Текст рассылки</Label>
            <span className="text-xs text-muted-foreground">
              {text.length} / {BROADCAST_MAX_LENGTH}
            </span>
          </div>
          <Textarea
            id="broadcast-text"
            rows={5}
            placeholder="Здравствуйте! У нас новости…"
            aria-invalid={Boolean(form.formState.errors.text)}
            {...form.register('text')}
          />
          {form.formState.errors.text ? (
            <p className="text-xs text-destructive">{form.formState.errors.text.message}</p>
          ) : (
            <FieldHint className="mt-0">
              Сообщение уйдёт от имени бота. Учитывайте блокировки и частоту отправки.
            </FieldHint>
          )}
        </div>

        <div className="rounded-2xl border border-sky-400/15 bg-sky-400/[0.04] p-3">
          <p className="text-[11px] tracking-wide text-muted-foreground uppercase">
            Предпросмотр
          </p>
          <div className="mt-2 max-w-md rounded-2xl rounded-bl-md border border-sky-400/20 bg-sky-400/[0.08] p-3 text-sm whitespace-pre-wrap text-foreground">
            {text.trim() || 'Текст сообщения появится здесь'}
          </div>
        </div>

        <div className="flex items-center gap-3">
          <Button
            type="submit"
            disabled={
              createBroadcast.isPending ||
              tagCount === 0 ||
              form.formState.isSubmitting
            }
          >
            {createBroadcast.isPending ? <Loader2 className="animate-spin" /> : <Send />}
            Отправить рассылку
          </Button>
          {tagCount === 0 ? (
            <FieldHint tone="error" className="mt-0">
              В выбранном сегменте нет получателей
            </FieldHint>
          ) : null}
        </div>
      </form>

      <section className="space-y-3">
        <div className="flex items-center justify-between">
          <h3 className="text-sm font-semibold text-foreground">История рассылок</h3>
          {broadcastsQuery.isFetching ? (
            <span className="flex items-center gap-1.5 text-xs text-muted-foreground">
              <Loader2 className="size-3.5 animate-spin" aria-hidden />
              Обновляем…
            </span>
          ) : null}
        </div>

        {broadcastsQuery.isPending ? (
          <div className="space-y-2" aria-busy="true">
            {Array.from({ length: 2 }).map((_, index) => (
              <div key={index} className="space-y-3 rounded-2xl border border-white/8 p-4">
                <div className="flex items-center gap-2">
                  <Skeleton className="h-5 w-24 rounded-full" />
                  <Skeleton className="h-3 w-32" />
                </div>
                <Skeleton className="h-3 w-full" />
                <Skeleton className="h-2 w-full rounded-full" />
              </div>
            ))}
          </div>
        ) : broadcastsQuery.isError ? (
          <EmptyState
            compact
            icon={TriangleAlert}
            title="Не удалось загрузить рассылки"
            description={getErrorMessage(broadcastsQuery.error)}
            action={
              <Button
                size="sm"
                variant="outline"
                onClick={() => void broadcastsQuery.refetch()}
                disabled={broadcastsQuery.isFetching}
              >
                <RefreshCw className={broadcastsQuery.isFetching ? 'animate-spin' : undefined} />
                Повторить
              </Button>
            }
          />
        ) : !broadcastsQuery.data || broadcastsQuery.data.length === 0 ? (
          <EmptyState
            compact
            icon={Megaphone}
            title="Рассылок пока не было"
            description="Запустите первую рассылку — прогресс доставки появится здесь."
          />
        ) : (
          <ul className="space-y-2">
            {broadcastsQuery.data.map((broadcast) => {
              const progress = broadcastProgress(broadcast)
              const isCancelling =
                cancelBroadcast.isPending && cancelBroadcast.variables === broadcast.id

              return (
                <li
                  key={broadcast.id}
                  className="rounded-2xl border border-white/8 bg-white/[0.025] p-4"
                >
                  <div className="flex flex-wrap items-center gap-2">
                    <Badge
                      variant="outline"
                      className={cn(
                        'rounded-full border px-2.5 py-0.5 text-[11px]',
                        STATUS_STYLES[broadcast.status],
                      )}
                    >
                      {broadcastStatusLabels[broadcast.status]}
                    </Badge>
                    <span className="text-xs text-muted-foreground">
                      {broadcast.tag ? `тег «${broadcast.tag}»` : 'все пользователи'} ·{' '}
                      {formatDateTime(broadcast.createdAt)}
                    </span>
                    {isBroadcastActive(broadcast.status) ? (
                      <Button
                        type="button"
                        variant="ghost"
                        size="sm"
                        className="ml-auto text-muted-foreground hover:text-destructive"
                        onClick={() => setCancelTarget(broadcast)}
                        disabled={isCancelling}
                      >
                        {isCancelling ? <Loader2 className="animate-spin" /> : <Ban />}
                        Отменить
                      </Button>
                    ) : null}
                  </div>

                  <p className="mt-2 line-clamp-2 text-sm whitespace-pre-wrap text-foreground">
                    {broadcast.text}
                  </p>

                  <div className="mt-3 space-y-1.5">
                    <div
                      role="progressbar"
                      aria-label="Прогресс рассылки"
                      aria-valuemin={0}
                      aria-valuemax={100}
                      aria-valuenow={progress}
                      className="h-2 overflow-hidden rounded-full bg-white/[0.06]"
                    >
                      <div
                        className="h-full rounded-full bg-primary transition-[width] duration-500"
                        style={{ width: `${progress}%` }}
                      />
                    </div>
                    <div className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted-foreground">
                      <span>
                        {broadcast.sent + broadcast.failed + broadcast.blocked} из{' '}
                        {broadcast.total}
                      </span>
                      <span className="text-success">доставлено: {broadcast.sent}</span>
                      {broadcast.failed > 0 ? (
                        <span className="text-destructive">ошибок: {broadcast.failed}</span>
                      ) : null}
                      {broadcast.blocked > 0 ? (
                        <span className="text-warning">заблокировали: {broadcast.blocked}</span>
                      ) : null}
                    </div>
                  </div>
                </li>
              )
            })}
          </ul>
        )}
      </section>

      <ConfirmDialog
        open={confirmOpen}
        onOpenChange={setConfirmOpen}
        title="Запустить рассылку?"
        description={
          <>
            Сообщение получат <span className="font-medium text-foreground">{tagCount}</span>{' '}
            {pluralize(tagCount, 'пользователь', 'пользователя', 'пользователей')}
            {selectedTag ? ` с тегом «${selectedTag}»` : ' — все пользователи бота'}. Отменить
            отправку можно до завершения.
          </>
        }
        confirmLabel="Запустить"
        pending={createBroadcast.isPending}
        onConfirm={() => void handleCreate()}
      />

      <ConfirmDialog
        open={Boolean(cancelTarget)}
        onOpenChange={(open) => !open && setCancelTarget(null)}
        title="Отменить рассылку?"
        description={
          <>
            Уже отправлено {cancelTarget?.sent ?? 0} из {cancelTarget?.total ?? 0}. Остальные
            сообщения отправлены не будут.
          </>
        }
        confirmLabel="Отменить рассылку"
        cancelLabel="Продолжить отправку"
        destructive
        pending={cancelBroadcast.isPending}
        onConfirm={() => void handleCancel()}
      />
    </div>
  )
}
