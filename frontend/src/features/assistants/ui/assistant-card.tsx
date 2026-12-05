import { Copy, FileText, MoreVertical, Pencil, Trash2, Webhook, Zap } from 'lucide-react'
import { Link } from 'react-router-dom'
import { toast } from 'sonner'

import { webhookStatusLabels, type Assistant, type WebhookStatus } from '@/entities/assistant'
import { getErrorMessage } from '@/shared/api/errors'
import { cn } from '@/shared/lib/cn'
import { Badge } from '@/shared/ui/badge'
import { Button } from '@/shared/ui/button'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '@/shared/ui/dropdown-menu'
import { GlassCard } from '@/shared/ui/glass-card'
import { Switch } from '@/shared/ui/switch'
import { Tooltip, TooltipContent, TooltipTrigger } from '@/shared/ui/tooltip'

import { useDuplicateAssistant, useSetAssistantActive } from '../hooks'
import { AssistantAvatar } from './assistant-avatar'

function ActiveBadge({ active }: { active: boolean }) {
  return (
    <Badge
      variant="outline"
      className={cn(
        'rounded-full border px-2.5 py-0.5 text-[11px]',
        active
          ? 'border-success/35 bg-success/12 text-success'
          : 'border-white/12 bg-white/[0.04] text-muted-foreground',
      )}
    >
      <span
        className={cn(
          'size-1.5 rounded-full',
          active ? 'bg-success shadow-[0_0_8px_2px_rgba(72,187,120,0.35)]' : 'bg-muted-foreground',
        )}
        aria-hidden
      />
      {active ? 'Активен' : 'Выключен'}
    </Badge>
  )
}

function WebhookBadge({ status, error }: { status: WebhookStatus; error: string | null }) {
  const styles: Record<WebhookStatus, string> = {
    ok: 'border-sky-400/30 bg-sky-400/10 text-sky-200',
    error: 'border-destructive/35 bg-destructive/10 text-destructive',
    none: 'border-white/12 bg-white/[0.04] text-muted-foreground',
  }

  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <Badge
          variant="outline"
          className={cn('rounded-full border px-2.5 py-0.5 text-[11px]', styles[status])}
        >
          <Webhook className="size-3" aria-hidden />
          Webhook
        </Badge>
      </TooltipTrigger>
      <TooltipContent side="top" className="max-w-64">
        {error || webhookStatusLabels[status]}
      </TooltipContent>
    </Tooltip>
  )
}

interface AssistantCardProps {
  workspaceId: string
  assistant: Assistant
  canManage: boolean
  onRename: (assistant: Assistant) => void
  onDelete: (assistant: Assistant) => void
}

export function AssistantCard({
  workspaceId,
  assistant,
  canManage,
  onRename,
  onDelete,
}: AssistantCardProps) {
  const toggle = useSetAssistantActive(workspaceId)
  const duplicate = useDuplicateAssistant(workspaceId)
  const assistantPath = `/workspaces/${workspaceId}/assistants/${assistant.id}`

  const handleDuplicate = async () => {
    try {
      const copy = await duplicate.mutateAsync(assistant.id)
      toast.success('Ассистент скопирован', { description: copy.name })
    } catch (error) {
      toast.error('Не удалось дублировать', { description: getErrorMessage(error) })
    }
  }

  return (
    <GlassCard interactive className="flex flex-col p-5">
      <div className="flex items-start gap-3">
        <Link to={assistantPath} aria-label={`Открыть ассистента ${assistant.name}`}>
          <AssistantAvatar assistant={assistant} />
        </Link>

        <div className="min-w-0 flex-1">
          <Link
            to={assistantPath}
            className="block truncate text-base font-semibold text-foreground transition-colors hover:text-primary"
          >
            {assistant.name}
          </Link>
          <p className="mt-0.5 truncate text-xs text-muted-foreground">
            {assistant.botUsername ? `@${assistant.botUsername}` : 'Бот не подключён'}
          </p>
        </div>

        <Switch
          checked={assistant.isActive}
          onCheckedChange={(checked) =>
            toggle.mutate({ assistantId: assistant.id, active: checked })
          }
          disabled={!canManage || toggle.isPending}
          aria-label={assistant.isActive ? 'Выключить ассистента' : 'Включить ассистента'}
        />
      </div>

      <div className="mt-4 flex flex-wrap items-center gap-2">
        <ActiveBadge active={assistant.isActive} />
        <WebhookBadge status={assistant.webhookStatus} error={assistant.webhookError} />
        {assistant.documentsCount !== null ? (
          <Badge
            variant="outline"
            className="rounded-full border-white/12 bg-white/[0.04] px-2.5 py-0.5 text-[11px] text-muted-foreground"
          >
            <FileText className="size-3" aria-hidden />
            {assistant.documentsCount} док.
          </Badge>
        ) : null}
        {!canManage ? (
          <Badge
            variant="outline"
            className="rounded-full border-white/10 bg-transparent px-2.5 py-0.5 text-[11px] text-muted-foreground/70"
          >
            только чтение
          </Badge>
        ) : null}
      </div>

      <div className="mt-5 flex items-center justify-between border-t border-white/8 pt-3">
        <Link
          to={assistantPath}
          className="inline-flex items-center gap-1.5 text-xs font-medium text-primary transition-colors hover:text-primary/80"
        >
          <Zap className="size-3.5" aria-hidden />
          Открыть
        </Link>

        {canManage ? (
          <DropdownMenu>
            <DropdownMenuTrigger asChild>
              <Button
                variant="ghost"
                size="icon-sm"
                aria-label={`Действия с ассистентом ${assistant.name}`}
              >
                <MoreVertical />
              </Button>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end" className="w-52">
              <DropdownMenuItem onSelect={() => onRename(assistant)}>
                <Pencil />
                Переименовать
              </DropdownMenuItem>
              <DropdownMenuItem
                disabled={duplicate.isPending}
                onSelect={() => void handleDuplicate()}
              >
                <Copy />
                Дублировать
              </DropdownMenuItem>
              <DropdownMenuSeparator />
              <DropdownMenuItem variant="destructive" onSelect={() => onDelete(assistant)}>
                <Trash2 />
                Удалить
              </DropdownMenuItem>
            </DropdownMenuContent>
          </DropdownMenu>
        ) : null}
      </div>
    </GlassCard>
  )
}

export function AssistantCardSkeleton() {
  return (
    <div className="glass-subtle rounded-3xl p-5" aria-hidden>
      <div className="flex items-start gap-3">
        <div className="size-11 animate-pulse rounded-2xl bg-white/[0.06]" />
        <div className="flex-1 space-y-2">
          <div className="h-4 w-2/3 animate-pulse rounded bg-white/[0.06]" />
          <div className="h-3 w-1/3 animate-pulse rounded bg-white/[0.05]" />
        </div>
      </div>
      <div className="mt-4 flex gap-2">
        <div className="h-5 w-20 animate-pulse rounded-full bg-white/[0.05]" />
        <div className="h-5 w-24 animate-pulse rounded-full bg-white/[0.05]" />
      </div>
      <div className="mt-5 h-px bg-white/[0.06]" />
    </div>
  )
}
