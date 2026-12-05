import { Camera, Loader2, Upload } from 'lucide-react'
import { useRef } from 'react'
import { toast } from 'sonner'

import type { Assistant } from '@/entities/assistant'
import { getErrorMessage } from '@/shared/api/errors'
import { cn } from '@/shared/lib/cn'
import { getInitials } from '@/shared/lib/format'
import { Button } from '@/shared/ui/button'

import { useUploadAssistantAvatar } from '../hooks'

const ALLOWED_TYPES = ['image/png', 'image/jpeg', 'image/webp']
const MAX_AVATAR_SIZE = 2 * 1024 * 1024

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

interface AvatarUploaderProps {
  workspaceId: string
  assistant: Assistant
  canManage: boolean
}

export function AvatarUploader({ workspaceId, assistant, canManage }: AvatarUploaderProps) {
  const inputRef = useRef<HTMLInputElement>(null)
  const upload = useUploadAssistantAvatar(workspaceId, assistant.id)

  const handleFile = async (file: File | undefined) => {
    if (!file) return

    if (!ALLOWED_TYPES.includes(file.type)) {
      toast.error('Неподдерживаемый формат', {
        description: 'Загрузите PNG, JPEG или WebP',
      })
      return
    }

    if (file.size > MAX_AVATAR_SIZE) {
      toast.error('Файл слишком большой', { description: 'Максимальный размер — 2 МБ' })
      return
    }

    try {
      await upload.mutateAsync(file)
      toast.success('Аватар обновлён')
    } catch (error) {
      toast.error('Не удалось загрузить аватар', { description: getErrorMessage(error) })
    }
  }

  return (
    <div className="flex items-center gap-4">
      <div className="relative">
        <AssistantAvatar assistant={assistant} className="size-16 rounded-3xl text-lg" />
        {canManage ? (
          <span className="absolute -right-1.5 -bottom-1.5 flex size-7 items-center justify-center rounded-full border border-white/15 bg-background/90 text-muted-foreground">
            {upload.isPending ? (
              <Loader2 className="size-3.5 animate-spin" />
            ) : (
              <Camera className="size-3.5" aria-hidden />
            )}
          </span>
        ) : null}
      </div>

      <div className="min-w-0">
        <p className="text-sm font-medium text-foreground">Аватар ассистента</p>
        <p className="mt-0.5 text-xs text-muted-foreground">PNG, JPEG или WebP до 2 МБ</p>
        {canManage ? (
          <Button
            type="button"
            variant="outline"
            size="sm"
            className="mt-2"
            onClick={() => inputRef.current?.click()}
            disabled={upload.isPending}
          >
            <Upload />
            Загрузить
          </Button>
        ) : null}
        <input
          ref={inputRef}
          type="file"
          accept="image/png,image/jpeg,image/webp"
          className="hidden"
          aria-label="Загрузить аватар"
          onChange={(event) => {
            void handleFile(event.target.files?.[0])
            event.target.value = ''
          }}
        />
      </div>
    </div>
  )
}
