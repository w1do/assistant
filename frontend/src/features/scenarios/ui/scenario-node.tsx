import { Handle, Position, type NodeProps } from '@xyflow/react'
import {
  ClipboardList,
  Contact,
  CornerDownRight,
  LifeBuoy,
  MessageSquare,
  Play,
  UserRound,
} from 'lucide-react'
import type { LucideIcon } from 'lucide-react'

import { nodeActionLabels } from '@/entities/scenario'
import type { NodeActionKind } from '@/entities/scenario'
import { cn } from '@/shared/lib/cn'

import {
  DEFAULT_SOURCE_HANDLE,
  TARGET_HANDLE,
  buttonHandleId,
  type BuilderNode,
  type BuilderNodeType,
} from '../lib/builder-graph'

const NODE_META: Record<
  BuilderNodeType,
  { label: string; icon: LucideIcon; accent: string; handleColor: string }
> = {
  start: {
    label: 'Стартовая нода',
    icon: Play,
    accent: 'border-primary/40 bg-primary/[0.08]',
    handleColor: '#a78bfa',
  },
  message: {
    label: 'Нода ответа',
    icon: MessageSquare,
    accent: 'border-white/12 bg-white/[0.05]',
    handleColor: 'rgba(255, 255, 255, 0.5)',
  },
  fallback: {
    label: 'Fallback-нода',
    icon: LifeBuoy,
    accent: 'border-warning/35 bg-warning/[0.07]',
    handleColor: '#e0b341',
  },
}

const HANDLE_STYLE = {
  width: 8,
  height: 8,
  border: '1px solid rgba(9, 12, 24, 0.85)',
} as const

const ACTION_ICONS: Record<NodeActionKind, LucideIcon | null> = {
  none: null,
  handoff: UserRound,
  collect_contact: Contact,
  collect_lead: ClipboardList,
}

export function ScenarioNode({ data, type, selected }: NodeProps<BuilderNode>) {
  const meta = NODE_META[type]
  const Icon = meta.icon
  const ActionIcon = ACTION_ICONS[data.action]
  const hasText = data.text.trim().length > 0

  return (
    <div
      className={cn(
        'relative w-64 rounded-2xl border p-3 text-left backdrop-blur-xl transition-shadow motion-reduce:transition-none',
        'shadow-[0_28px_70px_-46px_rgba(0,0,0,0.95)]',
        meta.accent,
        selected && 'ring-2 ring-primary/55',
      )}
    >
      <Handle
        type="target"
        position={Position.Top}
        id={TARGET_HANDLE}
        style={{ ...HANDLE_STYLE, backgroundColor: meta.handleColor }}
      />

      <div className="flex items-center gap-1.5 text-[10px] font-semibold tracking-wide text-muted-foreground uppercase">
        <Icon className="size-3.5" aria-hidden />
        {meta.label}
      </div>

      <p
        className={cn(
          'mt-2 text-xs leading-relaxed break-words whitespace-pre-wrap',
          hasText ? 'text-foreground' : 'text-muted-foreground italic',
        )}
      >
        {hasText ? data.text : 'Текст ответа не задан'}
      </p>

      {data.buttons.length > 0 ? (
        <div className="mt-2.5 space-y-1.5">
          {data.buttons.map((button) => (
            <div
              key={button.id}
              className="relative flex items-center justify-between gap-2 rounded-lg border border-white/12 bg-white/[0.06] px-2 py-1 text-[11px] text-foreground"
            >
              <span className="truncate">{button.label.trim() || 'Без подписи'}</span>
              <CornerDownRight className="size-3 shrink-0 text-muted-foreground" aria-hidden />
              <Handle
                type="source"
                position={Position.Right}
                id={buttonHandleId(button.id)}
                style={{ ...HANDLE_STYLE, backgroundColor: meta.handleColor }}
              />
            </div>
          ))}
        </div>
      ) : null}

      {ActionIcon ? (
        <div className="mt-2.5 inline-flex items-center gap-1 rounded-full border border-white/12 bg-white/[0.05] px-2 py-0.5 text-[10px] text-muted-foreground">
          <ActionIcon className="size-3" aria-hidden />
          {nodeActionLabels[data.action]}
        </div>
      ) : null}

      <p className="mt-2 text-[10px] text-muted-foreground">или по смыслу сообщения ↓</p>

      <Handle
        type="source"
        position={Position.Bottom}
        id={DEFAULT_SOURCE_HANDLE}
        style={{ ...HANDLE_STYLE, backgroundColor: meta.handleColor }}
      />
    </div>
  )
}
