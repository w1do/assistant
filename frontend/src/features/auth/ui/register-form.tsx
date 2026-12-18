import { zodResolver } from '@hookform/resolvers/zod'
import { CircleAlert, Loader2, MailCheck, Send, UserPlus } from 'lucide-react'
import { useState } from 'react'
import { useForm } from 'react-hook-form'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import { toast } from 'sonner'

import { getErrorMessage } from '@/shared/api/errors'
import { Button } from '@/shared/ui/button'
import { FieldHint } from '@/shared/ui/field-hint'
import { Input } from '@/shared/ui/input'
import { Label } from '@/shared/ui/label'

import { useRegister, useResendConfirmation } from '../hooks'
import { registerSchema, type RegisterFormValues } from '../schemas'

export function RegisterForm() {
  const navigate = useNavigate()
  const location = useLocation()
  const register = useRegister()
  const resend = useResendConfirmation()
  const [serverError, setServerError] = useState<string | null>(null)
  const [pendingEmail, setPendingEmail] = useState<string | null>(null)
  const [resent, setResent] = useState(false)
  const redirectTo = (location.state as { from?: string } | null)?.from ?? '/workspaces'

  const form = useForm<RegisterFormValues>({
    resolver: zodResolver(registerSchema),
    defaultValues: { email: '', fullName: '', password: '', confirmPassword: '' },
  })

  const onSubmit = form.handleSubmit(async (values) => {
    setServerError(null)

    try {
      const result = await register.mutateAsync(values)
      if (result.requiresEmailConfirmation) {
        setPendingEmail(result.email)
        return
      }
      toast.success('Аккаунт создан', { description: 'Добро пожаловать в платформу' })
      navigate(redirectTo, { replace: true })
    } catch (error) {
      setServerError(getErrorMessage(error, 'Не удалось создать аккаунт. Попробуйте ещё раз'))
    }
  })

  const handleResend = async () => {
    if (!pendingEmail) return

    try {
      await resend.mutateAsync(pendingEmail)
      setResent(true)
      toast.success('Письмо отправлено', {
        description: `Проверьте почту ${pendingEmail}`,
      })
    } catch (error) {
      toast.error('Не удалось отправить письмо', {
        description: getErrorMessage(error),
      })
    }
  }

  if (pendingEmail) {
    return (
      <div className="space-y-5 text-center">
        <span className="mx-auto flex size-12 items-center justify-center rounded-2xl border border-success/30 bg-success/10 text-success">
          <MailCheck className="size-5" aria-hidden />
        </span>
        <div>
          <p className="text-base font-medium text-foreground">Проверьте почту</p>
          <p className="mt-1 text-sm text-muted-foreground">
            {resent
              ? `Письмо отправлено на ${pendingEmail}. Перейдите по ссылке из письма и войдите.`
              : `Мы отправили ссылку подтверждения на ${pendingEmail}. Перейдите по ней, чтобы активировать аккаунт, и войдите.`}
          </p>
        </div>
        <div className="grid gap-2">
          <Button asChild size="lg" className="w-full">
            <Link to="/login" state={location.state}>
              Войти
            </Link>
          </Button>
          <Button
            type="button"
            variant="outline"
            size="lg"
            className="w-full"
            onClick={() => void handleResend()}
            disabled={resend.isPending}
          >
            {resend.isPending ? <Loader2 className="animate-spin" /> : <Send />}
            {resend.isPending ? 'Отправляем…' : 'Отправить письмо повторно'}
          </Button>
        </div>
      </div>
    )
  }

  return (
    <form onSubmit={onSubmit} className="space-y-5" noValidate>
      {serverError ? (
        <div
          role="alert"
          className="flex items-start gap-2.5 rounded-2xl border border-destructive/30 bg-destructive/10 px-3.5 py-3 text-sm text-foreground"
        >
          <CircleAlert className="mt-0.5 size-4 shrink-0 text-destructive" aria-hidden />
          <span>{serverError}</span>
        </div>
      ) : null}

      <div className="space-y-2">
        <Label htmlFor="register-email">Email</Label>
        <Input
          id="register-email"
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
        <Label htmlFor="register-name">Как вас зовут</Label>
        <Input
          id="register-name"
          autoComplete="name"
          placeholder="Имя и фамилия"
          aria-invalid={Boolean(form.formState.errors.fullName)}
          {...form.register('fullName')}
        />
        {form.formState.errors.fullName ? (
          <p className="text-xs text-destructive">{form.formState.errors.fullName.message}</p>
        ) : null}
      </div>

      <div className="space-y-2">
        <Label htmlFor="register-password">Пароль</Label>
        <Input
          id="register-password"
          type="password"
          autoComplete="new-password"
          placeholder="Минимум 8 символов"
          aria-invalid={Boolean(form.formState.errors.password)}
          {...form.register('password')}
        />
        {form.formState.errors.password ? (
          <p className="text-xs text-destructive">{form.formState.errors.password.message}</p>
        ) : (
          <FieldHint className="mt-0">Минимум 8 символов. Хранится только в виде хеша.</FieldHint>
        )}
      </div>

      <div className="space-y-2">
        <Label htmlFor="register-password-confirm">Повторите пароль</Label>
        <Input
          id="register-password-confirm"
          type="password"
          autoComplete="new-password"
          placeholder="Ещё раз"
          aria-invalid={Boolean(form.formState.errors.confirmPassword)}
          {...form.register('confirmPassword')}
        />
        {form.formState.errors.confirmPassword ? (
          <p className="text-xs text-destructive">
            {form.formState.errors.confirmPassword.message}
          </p>
        ) : null}
      </div>

      <Button type="submit" size="lg" className="w-full" disabled={register.isPending}>
        {register.isPending ? <Loader2 className="animate-spin" /> : <UserPlus />}
        {register.isPending ? 'Создаём аккаунт…' : 'Создать аккаунт'}
      </Button>

      <FieldHint className="mt-0 justify-center">
        Уже есть аккаунт?{' '}
        <Link
          to="/login"
          state={location.state}
          className="font-medium text-primary underline-offset-4 hover:underline"
        >
          Войти
        </Link>
      </FieldHint>
    </form>
  )
}
