import { Ban, KeyRound, Loader2, Plus, RefreshCw, RotateCcw, ShieldAlert, Terminal } from 'lucide-react'
import { useState } from 'react'
import { toast } from 'sonner'

import { API_KEY_SCOPES, type ApiKey, type ApiKeyCreated, type ApiKeyScope } from '@/entities/api-key'
import { useUpdateAssistant, type Assistant } from '@/entities/assistant'
import { apiDocsUrl, publicApiQueryUrl } from '@/shared/api/endpoints'
import { getErrorMessage, isApiError } from '@/shared/api/errors'
import { cn } from '@/shared/lib/cn'
import { formatDate, formatDateTime } from '@/shared/lib/format'
import { Badge } from '@/shared/ui/badge'
import { Button } from '@/shared/ui/button'
import { ConfirmDialog } from '@/shared/ui/confirm-dialog'
import { EmptyState } from '@/shared/ui/empty-state'
import { Skeleton } from '@/shared/ui/skeleton'
import { Switch } from '@/shared/ui/switch'

import { API_KEY_SCOPE_LABELS } from '../scopes'
import { useApiKeys, useCreateApiKey, useRevokeApiKey, useRotateApiKey } from '../hooks'
import { ApiKeyScopesDialog } from './api-key-scopes-dialog'
import { RevealedKeyDialog } from './revealed-key-dialog'

const ROW_GRID =
  'grid w-full grid-cols-1 gap-2 border-b border-white/[0.06] px-3 py-3 text-left transition-colors last:border-0 hover:bg-white/[0.03] md:grid-cols-[minmax(0,1.1fr)_110px_150px_150px_auto] md:items-center md:gap-3'

interface ApiAccessPanelProps {
  assistant: Assistant
  canManage: boolean
}

function KeyRow({
  apiKey,
  onRevoke,
  revoking,
}: {
  apiKey: ApiKey
  onRevoke: (apiKey: ApiKey) => void
  revoking: boolean
}) {
  return (
    <div className={ROW_GRID}>
      <div className="min-w-0">
        <p className="truncate font-mono text-xs text-foreground">{apiKey.masked}</p>
        <div className="mt-1 flex flex-wrap gap-1">
          {apiKey.scopes.map((scope) => (
            <Badge
              key={scope}
              variant="outline"
              className="rounded-full border-white/10 bg-white/[0.04] px-1.5 py-0 text-[10px] font-normal text-muted-foreground"
            >
              {API_KEY_SCOPE_LABELS[scope]}
            </Badge>
          ))}
        </div>
        <p className="mt-0.5 text-[11px] text-muted-foreground">
          создан {formatDate(apiKey.createdAt)}
        </p>
      </div>

      <Badge
        variant="outline"
        className={cn(
          'w-fit rounded-full px-2 py-0.5 text-[11px]',
          apiKey.isActive
            ? 'border-success/35 bg-success/12 text-success'
            : 'border-white/12 bg-white/[0.04] text-muted-foreground',
        )}
      >
        {apiKey.isActive ? 'Активен' : 'Отозван'}
      </Badge>

      <span className="text-xs text-muted-foreground">
        {apiKey.lastUsedAt
          ? `использован ${formatDateTime(apiKey.lastUsedAt)}`
          : 'не использовался'}
      </span>

      <span className="text-xs text-muted-foreground">
        {apiKey.revokedAt ? `отозван ${formatDate(apiKey.revokedAt)}` : '—'}
      </span>

      <div className="flex justify-start md:justify-end">
        {apiKey.isActive ? (
          <Button
            type="button"
            variant="ghost"
            size="sm"
            onClick={() => onRevoke(apiKey)}
            disabled={revoking}
            aria-label={`Отозвать ключ ${apiKey.masked}`}
          >
            {revoking ? <Loader2 className="animate-spin" /> : <Ban />}
            Отозвать
          </Button>
        ) : null}
      </div>
    </div>
  )
}

export function ApiAccessPanel({ assistant, canManage }: ApiAccessPanelProps) {
  const workspaceId = assistant.workspaceId
  const assistantId = assistant.id
  const [revealed, setRevealed] = useState<ApiKeyCreated | null>(null)
  const keysQuery = useApiKeys(workspaceId, assistantId)
  const createKey = useCreateApiKey(workspaceId, assistantId, setRevealed)
  const rotateKey = useRotateApiKey(workspaceId, assistantId, setRevealed)
  const revokeKey = useRevokeApiKey(workspaceId, assistantId)
  const updateAssistant = useUpdateAssistant(workspaceId, assistantId)

  const [rotateOpen, setRotateOpen] = useState(false)
  const [createOpen, setCreateOpen] = useState(false)
  const [revokeTarget, setRevokeTarget] = useState<ApiKey | null>(null)
  const [disableApiOpen, setDisableApiOpen] = useState(false)

  if (!canManage) {
    return (
      <EmptyState
        icon={ShieldAlert}
        title="Раздел доступен администраторам"
        description="Ключи API видит и выпускает владелец или администратор проекта."
      />
    )
  }

  const keys = keysQuery.data ?? []
  const activeKey = keys.find((apiKey) => apiKey.isActive) ?? null
  const queryUrl = publicApiQueryUrl.startsWith('http')
    ? publicApiQueryUrl
    : `${window.location.origin}${publicApiQueryUrl}`
  const curlExample = [
    `curl -X POST "${queryUrl}" \\`,
    '  -H "Authorization: Bearer $ASSISTANT_API_KEY" \\',
    '  -H "Content-Type: application/json" \\',
    `  -d '{"assistant_id":"${assistantId}","message":"Сколько идёт доставка в Казань?","external_user_id":"avito-user-42","channel":"avito"}'`,
  ].join('\n')

  const handleCreate = async (scopes: ApiKeyScope[]) => {
    try {
      await createKey.mutateAsync(scopes)
      setCreateOpen(false)
    } catch (error) {
      toast.error('Не удалось создать ключ', {
        description:
          isApiError(error) && error.status === 409
            ? 'У ассистента уже есть активный ключ — используйте перевыпуск'
            : getErrorMessage(error),
      })
      void keysQuery.refetch()
    }
  }

  const setApiEnabled = async (enabled: boolean): Promise<boolean> => {
    try {
      await updateAssistant.mutateAsync({ apiEnabled: enabled })
      toast.success(enabled ? 'API включён' : 'API выключен', {
        description: enabled
          ? 'Публичный API снова принимает запросы с ключом.'
          : 'Запросы к публичному API теперь получают ошибку 403.',
      })
      return true
    } catch (error) {
      toast.error('Не удалось изменить доступ к API', { description: getErrorMessage(error) })
      return false
    }
  }

  const handleApiSwitch = (checked: boolean) => {
    if (checked) {
      void setApiEnabled(true)
      return
    }
    setDisableApiOpen(true)
  }

  const handleDisableApi = async () => {
    if (await setApiEnabled(false)) {
      setDisableApiOpen(false)
    }
  }

  const handleCloseRevealed = () => {
    setRevealed(null)
    createKey.reset()
    rotateKey.reset()
  }

  const handleRotate = async (scopes: ApiKeyScope[]) => {
    try {
      await rotateKey.mutateAsync(scopes)
      setRotateOpen(false)
    } catch (error) {
      toast.error('Не удалось перевыпустить ключ', { description: getErrorMessage(error) })
    }
  }

  const handleRevoke = async () => {
    if (!revokeTarget) return

    try {
      await revokeKey.mutateAsync(revokeTarget.id)
      toast.success('Ключ отозван', { description: revokeTarget.masked })
      setRevokeTarget(null)
    } catch (error) {
      toast.error('Не удалось отозвать ключ', { description: getErrorMessage(error) })
    }
  }

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-start justify-between gap-4 rounded-2xl border border-white/10 bg-white/[0.03] p-4">
        <div>
          <p className="text-sm font-medium text-foreground">API включён</p>
          <p className="mt-1 max-w-xl text-xs leading-relaxed text-muted-foreground">
            Публичный API принимает запросы с ключом. Выключенный API отвечает 403.
          </p>
        </div>
        <Switch
          checked={assistant.apiEnabled}
          onCheckedChange={handleApiSwitch}
          disabled={updateAssistant.isPending}
          aria-label="API включён"
        />
      </div>

      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-sm text-muted-foreground">
          {activeKey ? (
            <>
              Активный ключ:{' '}
              <span className="font-mono text-xs text-foreground">{activeKey.masked}</span>
            </>
          ) : (
            'Активного ключа нет — внешние сервисы пока не могут обращаться к ассистенту.'
          )}
        </p>

        <div className="flex flex-wrap items-center gap-2">
          {keysQuery.isFetching ? (
            <span className="flex items-center gap-1.5 text-xs text-muted-foreground">
              <Loader2 className="size-3.5 animate-spin" aria-hidden />
              Обновляем…
            </span>
          ) : null}

          {activeKey ? (
            <Button
              type="button"
              variant="outline"
              onClick={() => setRotateOpen(true)}
              disabled={rotateKey.isPending}
            >
              {rotateKey.isPending ? <Loader2 className="animate-spin" /> : <RotateCcw />}
              Перевыпустить
            </Button>
          ) : (
            <Button
              type="button"
              onClick={() => setCreateOpen(true)}
              disabled={createKey.isPending}
            >
              {createKey.isPending ? <Loader2 className="animate-spin" /> : <Plus />}
              Создать ключ
            </Button>
          )}
        </div>
      </div>

      <div className="overflow-hidden rounded-2xl border border-white/8">
        <div className="hidden grid-cols-[minmax(0,1.1fr)_110px_150px_150px_auto] gap-3 border-b border-white/8 bg-white/[0.03] px-3 py-2 text-[11px] tracking-wide text-muted-foreground uppercase md:grid">
          <span>Ключ</span>
          <span>Статус</span>
          <span>Последнее использование</span>
          <span>Отозван</span>
          <span className="sr-only">Действия</span>
        </div>

        {keysQuery.isPending ? (
          <div className="space-y-2 p-3" aria-busy="true">
            {Array.from({ length: 2 }).map((_, index) => (
              <div key={index} className="flex items-center gap-3 px-1 py-2">
                <div className="flex-1 space-y-2">
                  <Skeleton className="h-3.5 w-48" />
                  <Skeleton className="h-3 w-28" />
                </div>
                <Skeleton className="h-5 w-20 rounded-full" />
              </div>
            ))}
          </div>
        ) : keysQuery.isError ? (
          <div className="p-3">
            <EmptyState
              compact
              icon={KeyRound}
              title="Не удалось загрузить ключи"
              description={getErrorMessage(keysQuery.error)}
              action={
                <Button
                  size="sm"
                  variant="outline"
                  onClick={() => void keysQuery.refetch()}
                  disabled={keysQuery.isFetching}
                >
                  <RefreshCw className={keysQuery.isFetching ? 'animate-spin' : undefined} />
                  Повторить
                </Button>
              }
            />
          </div>
        ) : keys.length === 0 ? (
          <div className="p-3">
            <EmptyState
              compact
              icon={KeyRound}
              title="Ключ ещё не выпущен"
              description="Создайте ключ, чтобы отправлять запросы к ассистенту из Avito, MAX или своего сервиса."
            />
          </div>
        ) : (
          keys.map((apiKey) => (
            <KeyRow
              key={apiKey.id}
              apiKey={apiKey}
              onRevoke={setRevokeTarget}
              revoking={revokeKey.isPending && revokeKey.variables === apiKey.id}
            />
          ))
        )}
      </div>

      <div className="rounded-2xl border border-white/8 bg-white/[0.02] p-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="flex items-center gap-2 text-sm font-medium text-foreground">
            <Terminal className="size-4 text-primary" aria-hidden />
            Пример запроса
          </h3>
          <a
            href={apiDocsUrl}
            target="_blank"
            rel="noreferrer"
            className="text-xs text-primary underline-offset-4 hover:underline"
          >
            Swagger — все эндпоинты и коды ошибок
          </a>
        </div>
        <p className="mt-1 text-xs leading-relaxed text-muted-foreground">
          Ключ передаётся в заголовке Authorization. В ответ придёт текст, кнопки и ссылки ответа
          ассистента.
        </p>
        <div className="mt-3 max-w-full min-w-0 overflow-x-auto rounded-xl border border-white/8 bg-black/35">
          <pre className="w-max min-w-full p-3 font-mono text-[11px] leading-relaxed text-foreground">
            {curlExample}
          </pre>
        </div>
      </div>

      <RevealedKeyDialog apiKey={revealed} onClose={handleCloseRevealed} />

      {createOpen ? (
        <ApiKeyScopesDialog
          mode="create"
          initialScopes={[...API_KEY_SCOPES]}
          pending={createKey.isPending}
          onClose={() => setCreateOpen(false)}
          onConfirm={(scopes) => void handleCreate(scopes)}
        />
      ) : null}

      {rotateOpen && activeKey ? (
        <ApiKeyScopesDialog
          mode="rotate"
          initialScopes={activeKey.scopes}
          pending={rotateKey.isPending}
          onClose={() => setRotateOpen(false)}
          onConfirm={(scopes) => void handleRotate(scopes)}
        />
      ) : null}

      <ConfirmDialog
        open={disableApiOpen}
        onOpenChange={setDisableApiOpen}
        title="Выключить API?"
        description="Публичный API начнёт отвечать 403: Avito, MAX и ваши сервисы перестанут получать ответы ассистента. Ключ останется в списке и снова заработает после включения."
        confirmLabel="Выключить"
        destructive
        onConfirm={() => void handleDisableApi()}
        pending={updateAssistant.isPending}
      />

      <ConfirmDialog
        open={revokeTarget !== null}
        onOpenChange={(open) => {
          if (!open) setRevokeTarget(null)
        }}
        title="Отозвать ключ?"
        description={
          revokeTarget
            ? `Запросы с ключом ${revokeTarget.masked} начнут получать 401. Отозванный ключ восстановить нельзя.`
            : undefined
        }
        confirmLabel="Отозвать"
        destructive
        onConfirm={() => void handleRevoke()}
        pending={revokeKey.isPending}
      />
    </div>
  )
}
