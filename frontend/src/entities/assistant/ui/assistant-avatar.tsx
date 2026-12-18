import type { Assistant } from '../types'
import { cn } from '@/shared/lib/cn'
import { getInitials } from '@/shared/lib/format'

export function AssistantAvatar({
  assistant,
  className,
}: {
  assistant: Pick<Assistant, 'name' | 'avatarUrl'>
  className?: string
}) {
  return (
    <span
      className={cn(
        'flex size-11 shrink-0 items-center justify-center overflow-hidden rounded-2xl border border-white/12 bg-linear-to-br from-primary/35 to-sky-400/15 text-sm font-semibold text-foreground shadow-[inset_0_1px_0_rgba(255,255,255,0.16)]',
        className,
      )}
    >
      {assistant.avatarUrl ? (
        <img src={assistant.avatarUrl} alt="" className="size-full object-cover" loading="lazy" />
      ) : (
        getInitials(assistant.name)
      )}
    </span>
  )
}
