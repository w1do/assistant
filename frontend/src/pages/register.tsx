import { AuthLayout } from '@/features/auth/ui/auth-layout'
import { RegisterForm } from '@/features/auth/ui/register-form'

export function RegisterPage() {
  return (
    <AuthLayout
      title="Создайте аккаунт"
      description="Один аккаунт — все ваши проекты и Telegram-ассистенты. Первый проект создаётся сразу после регистрации."
    >
      <RegisterForm />
    </AuthLayout>
  )
}
