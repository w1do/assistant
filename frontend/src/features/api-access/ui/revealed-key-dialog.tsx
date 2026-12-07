import { Check, Copy, KeyRound } from 'lucide-react'
import { useState } from 'react'
import { toast } from 'sonner'

import type { ApiKeyCreated } from '@/entities/api-key'
import { Button } from '@/shared/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/shared/ui/dialog'
import { FieldHint } from '@/shared/ui/field-hint'

interface RevealedKeyDialogProps {
  apiKey: ApiKeyCreated | null
  onClose: () => void
}

export function RevealedKeyDialog({ apiKey, onClose }: RevealedKeyDialogProps) {
  const [copied, setCopied] = useState(false)

  if (!apiKey) {
    return null
  }

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(apiKey.key)
      setCopied(true)
      toast.success('Ключ скопирован')
    } catch {
      toast.error('Не удалось скопировать ключ', {
        description: 'Выделите значение и скопируйте его вручную',
      })
    }
  }

  return (
    <Dialog
      open
      onOpenChange={(open) => {
        if (!open) {
          onClose()
        }
      }}
    >
      <DialogContent className="glass-panel gap-5 border-white/12 sm:max-w-lg">
        <DialogHeader className="gap-2">
          <DialogTitle className="flex items-center gap-2">
            <KeyRound className="size-4 text-primary" aria-hidden />
            Ключ API готов
          </DialogTitle>
          <DialogDescription className="leading-relaxed">
            Скопируйте ключ сейчас: сервер хранит только хеш, и повторно это значение показать
            нельзя.
          </DialogDescription>
        </DialogHeader>

        <div className="flex items-start gap-2 rounded-2xl border border-white/10 bg-black/30 p-3">
          <code className="min-w-0 flex-1 font-mono text-xs break-all text-foreground select-all">
            {apiKey.key}
          </code>
          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={() => void handleCopy()}
            aria-label="Скопировать ключ"
          >
            {copied ? <Check /> : <Copy />}
            {copied ? 'Скопировано' : 'Скопировать'}
          </Button>
        </div>

        <FieldHint className="mt-0">
          Передавайте ключ в заголовке{' '}
          <span className="font-mono">Authorization: Bearer &lt;ключ&gt;</span>.
        </FieldHint>

        <DialogFooter>
          <Button type="button" onClick={onClose}>
            Понятно
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
