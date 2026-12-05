import { useState, type ReactNode } from 'react'

import { Button } from '@/shared/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/shared/ui/dialog'
import { Input } from '@/shared/ui/input'
import { Label } from '@/shared/ui/label'

interface ConfirmDialogProps {
  open: boolean
  onOpenChange: (open: boolean) => void
  title: string
  description?: ReactNode
  confirmLabel?: string
  cancelLabel?: string
  onConfirm: () => void
  pending?: boolean
  destructive?: boolean
  requireText?: string
  requireTextLabel?: string
}

export function ConfirmDialog({
  open,
  onOpenChange,
  title,
  description,
  confirmLabel = 'Подтвердить',
  cancelLabel = 'Отмена',
  onConfirm,
  pending = false,
  destructive = false,
  requireText,
  requireTextLabel,
}: ConfirmDialogProps) {
  const [typed, setTyped] = useState('')

  const confirmationReady = !requireText || typed === requireText

  if (!open) {
    return null
  }

  return (
    <Dialog
      open
      onOpenChange={(nextOpen) => {
        if (!nextOpen) {
          setTyped('')
        }
        if (!pending) {
          onOpenChange(nextOpen)
        }
      }}
    >
      <DialogContent className="glass-panel gap-5 border-white/12 sm:max-w-md">
        <DialogHeader className="gap-2">
          <DialogTitle>{title}</DialogTitle>
          {description ? (
            <DialogDescription className="leading-relaxed">{description}</DialogDescription>
          ) : null}
        </DialogHeader>

        {requireText ? (
          <div className="space-y-2">
            <Label htmlFor="confirm-dialog-input">
              {requireTextLabel ?? `Введите «${requireText}», чтобы подтвердить`}
            </Label>
            <Input
              id="confirm-dialog-input"
              value={typed}
              onChange={(event) => setTyped(event.target.value)}
              autoComplete="off"
              autoFocus
            />
          </div>
        ) : null}

        <DialogFooter className="gap-2">
          <Button
            type="button"
            variant="ghost"
            onClick={() => onOpenChange(false)}
            disabled={pending}
          >
            {cancelLabel}
          </Button>
          <Button
            type="button"
            variant={destructive ? 'destructive' : 'default'}
            onClick={onConfirm}
            disabled={pending || !confirmationReady}
          >
            {pending ? 'Подождите…' : confirmLabel}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
