import { FileUp, Loader2, UploadCloud } from 'lucide-react'
import { useRef, useState } from 'react'
import { toast } from 'sonner'

import { getErrorMessage } from '@/shared/api/errors'
import { cn } from '@/shared/lib/cn'
import { Button } from '@/shared/ui/button'
import { FieldHint } from '@/shared/ui/field-hint'
import { pluralize } from '@/shared/lib/format'

import { useUploadDocuments } from '../hooks'
import {
  ALLOWED_EXTENSIONS,
  MAX_DOCUMENTS,
  MAX_FILE_SIZE_BYTES,
  validateUploadFiles,
  type RejectedUploadFile,
} from '../lib/validate-files'

interface DocumentUploaderProps {
  workspaceId: string
  assistantId: string
  existingCount: number
  canManage: boolean
}

export function DocumentUploader({
  workspaceId,
  assistantId,
  existingCount,
  canManage,
}: DocumentUploaderProps) {
  const inputRef = useRef<HTMLInputElement>(null)
  const upload = useUploadDocuments(workspaceId, assistantId)
  const [dragging, setDragging] = useState(false)
  const [rejected, setRejected] = useState<RejectedUploadFile[]>([])

  const remaining = Math.max(MAX_DOCUMENTS - existingCount, 0)
  const disabled = !canManage || upload.isPending || remaining <= 0

  const handleFiles = async (files: File[]) => {
    if (files.length === 0) return

    const result = validateUploadFiles(files, existingCount)
    setRejected(result.rejected)

    if (result.accepted.length === 0) {
      return
    }

    try {
      await upload.mutateAsync(result.accepted as File[])
      toast.success('Документы отправлены на индексацию', {
        description: `${result.accepted.length} ${pluralize(
          result.accepted.length,
          'файл',
          'файла',
          'файлов',
        )} в очереди`,
      })
    } catch (error) {
      toast.error('Не удалось загрузить документы', {
        description: getErrorMessage(error),
      })
    }
  }

  return (
    <div className="space-y-2">
      <div
        className={cn(
          'flex flex-col items-center justify-center gap-2 rounded-2xl border border-dashed border-white/14 bg-white/[0.02] px-5 py-8 text-center transition-colors',
          dragging && 'border-primary/45 bg-primary/[0.07]',
          disabled && 'opacity-60',
        )}
        onDragOver={(event) => {
          event.preventDefault()
          if (!disabled) setDragging(true)
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={(event) => {
          event.preventDefault()
          setDragging(false)
          if (!disabled) {
            void handleFiles(Array.from(event.dataTransfer.files))
          }
        }}
      >
        <span className="flex size-11 items-center justify-center rounded-2xl border border-white/10 bg-white/[0.04] text-primary">
          {upload.isPending ? (
            <Loader2 className="size-5 animate-spin" aria-hidden />
          ) : (
            <UploadCloud className="size-5" aria-hidden />
          )}
        </span>
        <p className="text-sm text-foreground">
          {remaining <= 0
            ? 'Достигнут лимит документов'
            : 'Перетащите файлы сюда или выберите вручную'}
        </p>
        <Button
          type="button"
          variant="outline"
          size="sm"
          disabled={disabled}
          onClick={() => inputRef.current?.click()}
        >
          <FileUp />
          {upload.isPending ? 'Загружаем…' : 'Выбрать файлы'}
        </Button>
        <p className="text-xs text-muted-foreground">
          {ALLOWED_EXTENSIONS.join(', ').toUpperCase()} · до{' '}
          {Math.round(MAX_FILE_SIZE_BYTES / 1024 / 1024)} МБ · осталось {remaining} из{' '}
          {MAX_DOCUMENTS}
        </p>
        <input
          ref={inputRef}
          type="file"
          multiple
          accept={ALLOWED_EXTENSIONS.map((extension) => `.${extension}`).join(',')}
          className="hidden"
          aria-label="Выбрать документы для загрузки"
          onChange={(event) => {
            void handleFiles(Array.from(event.target.files ?? []))
            event.target.value = ''
          }}
        />
      </div>

      {!canManage ? (
        <FieldHint className="mt-0">
          Загружать и удалять документы может владелец, администратор или редактор с правом
          загрузки.
        </FieldHint>
      ) : rejected.length > 0 ? (
        <ul className="space-y-1" aria-live="polite">
          {rejected.map((item) => (
            <li key={`${item.code}-${item.file.name}`} className="text-xs text-destructive">
              {item.message}
            </li>
          ))}
        </ul>
      ) : (
        <FieldHint className="mt-0">
          Файлы индексируются в фоне: статус и прогресс появятся в списке ниже.
        </FieldHint>
      )}
    </div>
  )
}
