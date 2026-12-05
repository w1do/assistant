import { CheckCircle2, Loader2, Mail, ShieldCheck, TriangleAlert } from 'lucide-react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { toast } from 'sonner'

import { inviteStatusLabel, isInvitePending, type InvitePreview } from '@/entities/invite'
import { workspaceRoleLabels } from '@/entities/workspace'
import { useAuth } from '@/features/auth/auth-context'
import { AuthLayout } from '@/features/auth/ui/auth-layout'
import { useAcceptInvite, useInvite } from '@/features/invites/hooks'
import { getErrorMessage } from '@/shared/api/errors'
import { formatDate } from '@/shared/lib/format'
import { Badge } from '@/shared/ui/badge'
import { Button } from '@/shared/ui/button'
import { FieldHint } from '@/shared/ui/field-hint'
import { Skeleton } from '@/shared/ui/skeleton'

function InviteDetails({ invite }: { invite: InvitePreview }) {
  return (
    <div className="rounded-2xl border border-white/10 bg-white/[0.035] p-4">
      <p className="text-[11px] tracking-[0.18em] text-muted-foreground uppercase">Проект</p>
      <div className="mt-1 flex flex-wrap items-center gap-3">
        <h2 className="text-lg font-semibold text-foreground">{invite.workspaceName}</h2>
        <Badge variant="outline" className="rounded-full border-primary/30 bg-primary/12">
          {workspaceRoleLabels[invite.role]}
        </Badge>
      </div>

      <dl className="mt-4 space-y-2 text-sm">
        <div className="flex items-start gap-2 text-muted-foreground">
          <Mail className="mt-0.5 size-4 shrink-0" aria-hidden />
          <div>
            <dt className="sr-only">Email</dt>
            <dd>{invite.email}</dd>
          </div>
        </div>
        <div className="flex items-start gap-2 text-muted-foreground">
          <ShieldCheck className="mt-0.5 size-4 shrink-0" aria-hidden />
          <div>
            <dt className="sr-only">Срок действия</dt>
            <dd>Действует до {formatDate(invite.expiresAt)}</dd>
          </div>
        </div>
      </dl>
    </div>
  )
}

export function InvitePage() {
  const { token } = useParams<{ token: string }>()
  const navigate = useNavigate()
  const { status, isAuthenticated, user, refreshUser } = useAuth()
  const inviteQuery = useInvite(token)
  const acceptInvite = useAcceptInvite(token ?? '')

  const from = `/invite/${token ?? ''}`

  const handleAccept = async () => {
    try {
      const result = await acceptInvite.mutateAsync()
      await refreshUser()
      toast.success('Приглашение принято', {
        description: inviteQuery.data?.workspaceName,
      })
      navigate(result.workspaceId ? `/workspaces/${result.workspaceId}` : '/workspaces')
    } catch (error) {
      toast.error('Не удалось принять приглашение', {
        description: getErrorMessage(error),
      })
    }
  }

  return (
    <AuthLayout
      title="Приглашение в проект"
      description="Присоединитесь к рабочему пространству, чтобы управлять ассистентами и базой знаний."
    >
      {inviteQuery.isPending ? (
        <div className="space-y-4" aria-busy="true">
          <Skeleton className="h-28 rounded-2xl" />
          <Skeleton className="h-10 rounded-xl" />
          <p className="text-center text-sm text-muted-foreground">Загружаем приглашение…</p>
        </div>
      ) : inviteQuery.isError || !inviteQuery.data ? (
        <div className="space-y-4 text-center">
          <span className="mx-auto flex size-12 items-center justify-center rounded-2xl border border-destructive/30 bg-destructive/10 text-destructive">
            <TriangleAlert className="size-5" aria-hidden />
          </span>
          <div>
            <p className="text-base font-medium text-foreground">Приглашение недоступно</p>
            <p className="mt-1 text-sm text-muted-foreground">
              {getErrorMessage(inviteQuery.error, 'Ссылка устарела или приглашение было отозвано.')}
            </p>
          </div>
          <div className="flex flex-wrap justify-center gap-2">
            <Button asChild variant="outline">
              <Link to="/workspaces">К проектам</Link>
            </Button>
            {!isAuthenticated ? (
              <Button asChild>
                <Link to="/login">Войти</Link>
              </Button>
            ) : null}
          </div>
        </div>
      ) : (
        <div className="space-y-5">
          <InviteDetails invite={inviteQuery.data} />

          {!isInvitePending(inviteQuery.data.status) ? (
            <div className="space-y-3">
              <div
                role="status"
                className="flex items-start gap-2.5 rounded-2xl border border-warning/25 bg-warning/[0.08] p-3 text-sm text-foreground"
              >
                <TriangleAlert className="mt-0.5 size-4 shrink-0 text-warning" aria-hidden />
                <span>{inviteStatusLabel(inviteQuery.data.status)}</span>
              </div>
              {isAuthenticated ? (
                <Button asChild variant="outline" className="w-full">
                  <Link to="/workspaces">К проектам</Link>
                </Button>
              ) : null}
            </div>
          ) : status === 'loading' ? (
            <div className="flex items-center justify-center gap-2 py-3 text-sm text-muted-foreground">
              <Loader2 className="size-4 animate-spin" aria-hidden />
              Восстанавливаем сессию…
            </div>
          ) : !isAuthenticated ? (
            <div className="space-y-4">
              <FieldHint className="mt-0">
                Войдите или создайте аккаунт с email {inviteQuery.data.email}, чтобы принять
                приглашение. После входа вы вернётесь на эту страницу.
              </FieldHint>
              <div className="grid gap-2 sm:grid-cols-2">
                <Button asChild>
                  <Link to="/login" state={{ from }}>
                    Войти
                  </Link>
                </Button>
                <Button asChild variant="outline">
                  <Link to="/register" state={{ from }}>
                    Зарегистрироваться
                  </Link>
                </Button>
              </div>
            </div>
          ) : (
            <div className="space-y-3">
              {user && user.email !== inviteQuery.data.email ? (
                <FieldHint tone="error" className="mt-0">
                  Приглашение адресовано {inviteQuery.data.email}, а вы вошли как {user.email}.
                  Выйдите и войдите под нужным аккаунтом.
                </FieldHint>
              ) : null}
              <Button
                className="w-full"
                onClick={() => void handleAccept()}
                disabled={acceptInvite.isPending}
              >
                {acceptInvite.isPending ? <Loader2 className="animate-spin" /> : <CheckCircle2 />}
                Принять приглашение
              </Button>
            </div>
          )}
        </div>
      )}
    </AuthLayout>
  )
}
