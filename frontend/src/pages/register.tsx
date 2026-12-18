import { AuthLayout } from '@/features/auth/ui/auth-layout'
import { RegisterForm } from '@/features/auth/ui/register-form'

export function RegisterPage() {
  return (
    <AuthLayout
      title="Создайте аккаунт"
      description="Один аккаунт — все ваши проекты и Telegram-ассистенты. Мы пришлём ссылку для подтверждения email."
    >
      <RegisterForm />
    </AuthLayout>
  )
}
