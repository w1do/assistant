import { useState } from 'react'

import { API_KEY_SCOPES, type ApiKeyScope } from '@/entities/api-key'
import { Button } from '@/shared/ui/button'
import { Checkbox } from '@/shared/ui/checkbox'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/shared/ui/dialog'
import { Label } from '@/shared/ui/label'

import { API_KEY_SCOPE_HINTS, API_KEY_SCOPE_LABELS } from '../scopes'

interface ApiKeyScopesDialogProps {
  mode: 'create' | 'rotate'
  initialScopes: ApiKeyScope[]
  pending: boolean
  onClose: () => void
  onConfirm: (scopes: ApiKeyScope[]) => void
}

export function ApiKeyScopesDialog({
  mode,
  initialScopes,
  pending,
  onClose,
  onConfirm,
}: ApiKeyScopesDialogProps) {
  const [selected, setSelected] = useState<ApiKeyScope[]>(initialScopes)

  const toggle = (scope: ApiKeyScope, checked: boolean) => {
    setSelected((current) =>
      checked
        ? API_KEY_SCOPES.filter((item) => item === scope || current.includes(item))
        : current.filter((item) => item !== scope),
    )
  }

  const isCreate = mode === 'create'

  return (
    <Dialog
      open
      onOpenChange={(open) => {
        if (!open && !pending) {
          onClose()
        }
      }}
    >
      <DialogContent className="glass-panel gap-5 border-white/12 sm:max-w-md">
        <DialogHeader className="gap-2">
          <DialogTitle>{isCreate ? 'Новый ключ API' : 'Перевыпустить ключ?'}</DialogTitle>
          <DialogDescription className="leading-relaxed">
            {isCreate
              ? 'Отметьте, что разрешено ключу. Запрос без нужного права получит ошибку 403.'
              : 'Текущий ключ перестанет работать сразу: сервисы начнут получать 401. Отметьте права для нового ключа.'}
          </DialogDescription>
        </DialogHeader>

        <div className="space-y-3">
          {API_KEY_SCOPES.map((scope) => (
            <div key={scope} className="flex items-start gap-3">
              <Checkbox
                id={`api-key-scope-${scope}`}
                aria-label={API_KEY_SCOPE_LABELS[scope]}
                checked={selected.includes(scope)}
                onCheckedChange={(checked) => toggle(scope, checked === true)}
                disabled={pending}
              />
              <div className="min-w-0">
                <Label htmlFor={`api-key-scope-${scope}`}>{API_KEY_SCOPE_LABELS[scope]}</Label>
                <p className="mt-1 text-xs leading-relaxed text-muted-foreground">
                  {API_KEY_SCOPE_HINTS[scope]}
                </p>
              </div>
            </div>
          ))}
          {selected.length === 0 ? (
            <p className="text-xs text-destructive">Выберите хотя бы одно право</p>
          ) : null}
        </div>

        <DialogFooter className="gap-2">
          <Button type="button" variant="ghost" onClick={onClose} disabled={pending}>
            Отмена
          </Button>
          <Button
            type="button"
            onClick={() => onConfirm(selected)}
            disabled={pending || selected.length === 0}
          >
            {pending ? 'Подождите…' : isCreate ? 'Создать' : 'Перевыпустить ключ'}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
