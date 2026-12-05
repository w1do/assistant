import { AuthLayout } from '@/features/auth/ui/auth-layout'
import { LoginForm } from '@/features/auth/ui/login-form'

export function LoginPage() {
  return (
    <AuthLayout
      title="С возвращением"
      description="Войдите, чтобы управлять проектами, Telegram-ассистентами и базой знаний."
    >
      <LoginForm />
    </AuthLayout>
  )
}
