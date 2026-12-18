import { CheckCircle2, Loader2, MailCheck, TriangleAlert } from 'lucide-react'
import { useEffect, useRef } from 'react'
import { Link, useParams } from 'react-router-dom'

import { useAuth } from '@/features/auth/auth-context'
import { AuthLayout } from '@/features/auth/ui/auth-layout'
import { useConfirmEmail } from '@/features/auth/hooks'
import { getErrorMessage } from '@/shared/api/errors'
import { Button } from '@/shared/ui/button'

export function ConfirmEmailPage() {
  const { token } = useParams<{ token: string }>()
  const { isAuthenticated, refreshUser } = useAuth()
  const confirm = useConfirmEmail()
  const startedRef = useRef(false)

  useEffect(() => {
    if (!token || startedRef.current) {
      return
    }
    startedRef.current = true
    confirm.mutate(token, {
      onSuccess: () => {
        if (isAuthenticated) {
          void refreshUser()
        }
      },
    })
  }, [token, confirm, isAuthenticated, refreshUser])

  return (
    <AuthLayout
      title="Подтверждение email"
      description="Проверяем ссылку из письма — это займёт несколько секунд."
    >
      <div className="space-y-5 text-center">
        {!token || confirm.isError ? (
          <>
            <span className="mx-auto flex size-12 items-center justify-center rounded-2xl border border-destructive/30 bg-destructive/10 text-destructive">
              <TriangleAlert className="size-5" aria-hidden />
            </span>
            <div>
              <p className="text-base font-medium text-foreground">Не удалось подтвердить email</p>
              <p className="mt-1 text-sm text-muted-foreground">
                {getErrorMessage(
                  confirm.error,
                  'Ссылка подтверждения недействительна или устарела. Запросите новое письмо на странице входа.',
                )}
              </p>
            </div>
            <Button asChild variant="outline">
              <Link to={isAuthenticated ? '/workspaces' : '/login'}>
                {isAuthenticated ? 'К проектам' : 'Войти'}
              </Link>
            </Button>
          </>
        ) : confirm.isPending ? (
          <>
            <span className="mx-auto flex size-12 items-center justify-center rounded-2xl border border-white/12 bg-white/[0.04] text-primary">
              <Loader2 className="size-5 animate-spin" aria-hidden />
            </span>
            <p className="text-sm text-muted-foreground">Подтверждаем email…</p>
          </>
        ) : (
          <>
            <span className="mx-auto flex size-12 items-center justify-center rounded-2xl border border-success/30 bg-success/10 text-success">
              <MailCheck className="size-5" aria-hidden />
            </span>
            <div>
              <p className="text-base font-medium text-foreground">Email подтверждён</p>
              <p className="mt-1 text-sm text-muted-foreground">
                Спасибо! Теперь доступны все функции панели.
              </p>
            </div>
            <Button asChild>
              <Link to={isAuthenticated ? '/workspaces' : '/login'}>
                <CheckCircle2 />
                {isAuthenticated ? 'К проектам' : 'Войти'}
              </Link>
            </Button>
          </>
        )}
      </div>
    </AuthLayout>
  )
}
