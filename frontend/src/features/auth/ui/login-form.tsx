import { zodResolver } from '@hookform/resolvers/zod'
import { CircleAlert, Loader2, LogIn, Send } from 'lucide-react'
import { useState } from 'react'
import { Controller, useForm } from 'react-hook-form'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import { toast } from 'sonner'

import { getErrorMessage, isApiError } from '@/shared/api/errors'
import { Button } from '@/shared/ui/button'
import { Checkbox } from '@/shared/ui/checkbox'
import { FieldHint } from '@/shared/ui/field-hint'
import { Input } from '@/shared/ui/input'
import { Label } from '@/shared/ui/label'

import { useLogin, useResendConfirmation } from '../hooks'
import { loginSchema, type LoginFormValues } from '../schemas'

interface LocationState {
  from?: string
}

export function LoginForm() {
  const navigate = useNavigate()
  const location = useLocation()
  const login = useLogin()
  const resend = useResendConfirmation()
  const [serverError, setServerError] = useState<string | null>(null)
  const [needsConfirmation, setNeedsConfirmation] = useState(false)
  const [unconfirmedEmail, setUnconfirmedEmail] = useState<string | null>(null)
  const [resent, setResent] = useState(false)

  const form = useForm<LoginFormValues>({
    resolver: zodResolver(loginSchema),
    defaultValues: { email: '', password: '', rememberMe: false },
  })

  const redirectTo = (location.state as LocationState | null)?.from ?? '/workspaces'

  const onSubmit = form.handleSubmit(async (values) => {
    setServerError(null)
    setNeedsConfirmation(false)
    setUnconfirmedEmail(null)
    setResent(false)

    try {
      await login.mutateAsync(values)
      toast.success('Вы вошли в систему')
      navigate(redirectTo, { replace: true })
    } catch (error) {
      if (isApiError(error) && error.code === 'email_not_confirmed') {
        setNeedsConfirmation(true)
        setUnconfirmedEmail(values.email)
      }
      setServerError(getErrorMessage(error, 'Не удалось войти. Проверьте email и пароль'))
    }
  })

  const handleResend = async () => {
    if (!unconfirmedEmail) return

    try {
      await resend.mutateAsync(unconfirmedEmail)
      setResent(true)
      toast.success('Письмо отправлено', {
        description: `Проверьте почту ${unconfirmedEmail}`,
      })
    } catch (error) {
      toast.error('Не удалось отправить письмо', {
        description: getErrorMessage(error),
      })
    }
  }

  return (
    <form onSubmit={onSubmit} className="space-y-5" noValidate>
      {serverError ? (
        <div
          role="alert"
          className="flex items-start gap-2.5 rounded-2xl border border-destructive/30 bg-destructive/10 px-3.5 py-3 text-sm text-foreground"
        >
          <CircleAlert className="mt-0.5 size-4 shrink-0 text-destructive" aria-hidden />
          <div className="min-w-0 flex-1 space-y-2">
            <span className="block">{serverError}</span>
            {needsConfirmation ? (
              <div className="space-y-2">
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  onClick={() => void handleResend()}
                  disabled={resend.isPending}
                >
                  {resend.isPending ? <Loader2 className="animate-spin" /> : <Send />}
                  {resend.isPending ? 'Отправляем…' : 'Отправить письмо повторно'}
                </Button>
                {resent ? (
                  <p className="text-xs text-muted-foreground">
                    Письмо отправлено на {unconfirmedEmail}. Проверьте входящие и папку «Спам».
                  </p>
                ) : null}
              </div>
            ) : null}
          </div>
        </div>
      ) : null}

      <div className="space-y-2">
        <Label htmlFor="login-email">Email</Label>
        <Input
          id="login-email"
          type="email"
          inputMode="email"
          autoComplete="email"
          autoFocus
          placeholder="you@company.ru"
          aria-invalid={Boolean(form.formState.errors.email)}
          {...form.register('email')}
        />
        {form.formState.errors.email ? (
          <p className="text-xs text-destructive">{form.formState.errors.email.message}</p>
        ) : null}
      </div>

      <div className="space-y-2">
        <Label htmlFor="login-password">Пароль</Label>
        <Input
          id="login-password"
          type="password"
          autoComplete="current-password"
          placeholder="••••••••"
          aria-invalid={Boolean(form.formState.errors.password)}
          {...form.register('password')}
        />
        {form.formState.errors.password ? (
          <p className="text-xs text-destructive">{form.formState.errors.password.message}</p>
        ) : null}
      </div>

      <Controller
        control={form.control}
        name="rememberMe"
        render={({ field }) => (
          <div className="flex items-start gap-2.5">
            <Checkbox
              id="login-remember"
              checked={field.value}
              onCheckedChange={(checked) => field.onChange(checked === true)}
            />
            <div className="grid gap-1 leading-none">
              <Label htmlFor="login-remember" className="text-sm font-normal">
                Запомнить меня
              </Label>
              <p className="text-xs text-muted-foreground">
                Сессия сохранится до выхода, иначе — на 7 дней
              </p>
            </div>
          </div>
        )}
      />

      <Button type="submit" size="lg" className="w-full" disabled={login.isPending}>
        {login.isPending ? <Loader2 className="animate-spin" /> : <LogIn />}
        {login.isPending ? 'Входим…' : 'Войти'}
      </Button>

      <FieldHint className="mt-0 justify-center">
        Нет аккаунта?{' '}
        <Link
          to="/register"
          state={location.state}
          className="font-medium text-primary underline-offset-4 hover:underline"
        >
          Зарегистрироваться
        </Link>
      </FieldHint>
    </form>
  )
}
