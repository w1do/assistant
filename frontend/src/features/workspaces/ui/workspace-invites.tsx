import { zodResolver } from '@hookform/resolvers/zod'
import { Loader2, MailPlus, RefreshCw, TriangleAlert, X } from 'lucide-react'
import { Controller, useForm, useWatch } from 'react-hook-form'
import { toast } from 'sonner'

import {
  workspaceRoleDescriptions,
  workspaceRoleLabels,
  type WorkspaceRole,
} from '@/entities/workspace'
import { getErrorMessage } from '@/shared/api/errors'
import { formatDate } from '@/shared/lib/format'
import { Button } from '@/shared/ui/button'
import { EmptyState } from '@/shared/ui/empty-state'
import { FieldHint } from '@/shared/ui/field-hint'
import { Input } from '@/shared/ui/input'
import { Label } from '@/shared/ui/label'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/shared/ui/select'
import { Skeleton } from '@/shared/ui/skeleton'

import { useCreateInvite, useDeleteInvite, useWorkspaceInvites } from '../hooks'
import { inviteSchema, type InviteValues } from '../schemas'
import { WorkspaceRoleBadge } from './workspace-role-badge'

const INVITABLE_ROLES: WorkspaceRole[] = ['admin', 'editor']

interface WorkspaceInvitesProps {
  workspaceId: string
  canManage: boolean
}

export function WorkspaceInvites({ workspaceId, canManage }: WorkspaceInvitesProps) {
  const invitesQuery = useWorkspaceInvites(workspaceId)
  const createInvite = useCreateInvite(workspaceId)
  const deleteInvite = useDeleteInvite(workspaceId)

  const form = useForm<InviteValues>({
    resolver: zodResolver(inviteSchema),
    defaultValues: { email: '', role: 'editor' },
  })

  const selectedRole = useWatch({ control: form.control, name: 'role' })

  const onSubmit = form.handleSubmit(async (values) => {
    try {
      await createInvite.mutateAsync(values)
      toast.success('Приглашение отправлено', { description: values.email })
      form.resetField('email', { defaultValue: '' })
    } catch (error) {
      toast.error('Не удалось отправить приглашение', {
        description: getErrorMessage(error),
      })
    }
  })

  const handleRevoke = async (inviteId: string, email: string) => {
    try {
      await deleteInvite.mutateAsync(inviteId)
      toast.success('Приглашение отозвано', { description: email })
    } catch (error) {
      toast.error('Не удалось отозвать приглашение', {
        description: getErrorMessage(error),
      })
    }
  }

  return (
    <div className="space-y-6">
      {canManage ? (
        <form onSubmit={onSubmit} className="space-y-4" noValidate>
          <div className="grid gap-4 sm:grid-cols-[minmax(0,1fr)_180px]">
            <div className="space-y-2">
              <Label htmlFor="invite-email">Email участника</Label>
              <Input
                id="invite-email"
                type="email"
                inputMode="email"
                autoComplete="off"
                placeholder="colleague@company.ru"
                aria-invalid={Boolean(form.formState.errors.email)}
                {...form.register('email')}
              />
              {form.formState.errors.email ? (
                <p className="text-xs text-destructive">{form.formState.errors.email.message}</p>
              ) : null}
            </div>

            <div className="space-y-2">
              <Label htmlFor="invite-role">Роль</Label>
              <Controller
                control={form.control}
                name="role"
                render={({ field }) => (
                  <Select value={field.value} onValueChange={field.onChange}>
                    <SelectTrigger id="invite-role" className="w-full">
                      <SelectValue placeholder="Выберите роль" />
                    </SelectTrigger>
                    <SelectContent>
                      {INVITABLE_ROLES.map((role) => (
                        <SelectItem key={role} value={role}>
                          {workspaceRoleLabels[role]}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                )}
              />
            </div>
          </div>

          <FieldHint className="mt-0">{workspaceRoleDescriptions[selectedRole]}</FieldHint>

          <Button type="submit" disabled={createInvite.isPending}>
            {createInvite.isPending ? <Loader2 className="animate-spin" /> : <MailPlus />}
            Пригласить
          </Button>
        </form>
      ) : (
        <FieldHint tone="error" className="mt-0">
          Приглашать участников могут владелец и администратор проекта.
        </FieldHint>
      )}

      <div className="border-t border-white/8 pt-5">
        <h4 className="mb-3 text-sm font-medium text-foreground">Ожидают принятия</h4>

        {invitesQuery.isPending ? (
          <div className="space-y-2" aria-busy="true">
            {Array.from({ length: 2 }).map((_, index) => (
              <div key={index} className="flex items-center gap-3 rounded-2xl px-3 py-3">
                <div className="flex-1 space-y-2">
                  <Skeleton className="h-3.5 w-48" />
                  <Skeleton className="h-3 w-32" />
                </div>
                <Skeleton className="h-5 w-20 rounded-full" />
              </div>
            ))}
          </div>
        ) : invitesQuery.isError ? (
          <EmptyState
            compact
            icon={TriangleAlert}
            title="Не удалось загрузить приглашения"
            description={getErrorMessage(invitesQuery.error)}
            action={
              <Button
                size="sm"
                variant="outline"
                onClick={() => void invitesQuery.refetch()}
                disabled={invitesQuery.isFetching}
              >
                <RefreshCw className={invitesQuery.isFetching ? 'animate-spin' : undefined} />
                Повторить
              </Button>
            }
          />
        ) : !invitesQuery.data || invitesQuery.data.length === 0 ? (
          <EmptyState
            compact
            icon={MailPlus}
            title="Приглашений нет"
            description="Здесь появятся приглашения, которые ещё не приняты."
          />
        ) : (
          <ul className="divide-y divide-white/[0.06]">
            {invitesQuery.data.map((invite) => {
              const isRevoking = deleteInvite.isPending && deleteInvite.variables === invite.id

              return (
                <li key={invite.id} className="flex items-center gap-3 px-1 py-3">
                  <div className="min-w-0 flex-1">
                    <p className="truncate text-sm text-foreground">{invite.email}</p>
                    <p className="text-xs text-muted-foreground">
                      Действует до {formatDate(invite.expiresAt)}
                    </p>
                  </div>
                  <WorkspaceRoleBadge role={invite.role} />
                  {canManage ? (
                    <Button
                      type="button"
                      variant="ghost"
                      size="icon-sm"
                      onClick={() => void handleRevoke(invite.id, invite.email)}
                      disabled={isRevoking}
                      aria-label={`Отозвать приглашение для ${invite.email}`}
                    >
                      {isRevoking ? <Loader2 className="animate-spin" /> : <X className="size-4" />}
                    </Button>
                  ) : null}
                </li>
              )
            })}
          </ul>
        )}
      </div>
    </div>
  )
}
