import { zodResolver } from '@hookform/resolvers/zod'
import {
  BookOpen,
  Bot,
  Check,
  ChevronLeft,
  ChevronRight,
  KeyRound,
  Loader2,
  MessageSquare,
  Sparkles,
  UserRound,
} from 'lucide-react'
import { useCallback, useEffect, useRef, useState } from 'react'
import { Controller, useForm, useWatch } from 'react-hook-form'
import { useNavigate } from 'react-router-dom'
import { toast } from 'sonner'

import {
  assistantLanguageLabels,
  assistantToneLabels,
  type Assistant,
  type AssistantLanguage,
  type AssistantTone,
} from '@/entities/assistant'
import { getErrorMessage } from '@/shared/api/errors'
import { cn } from '@/shared/lib/cn'
import { Button } from '@/shared/ui/button'
import { ConfirmDialog } from '@/shared/ui/confirm-dialog'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from '@/shared/ui/dialog'
import { FieldHint } from '@/shared/ui/field-hint'
import { Input } from '@/shared/ui/input'
import { Label } from '@/shared/ui/label'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/shared/ui/select'
import { Textarea } from '@/shared/ui/textarea'

import { useCreateAssistant, useUpdateAssistant } from '@/features/assistants/hooks'
import {
  assistantPromptPresets,
  assistantWizardSchema,
  SYSTEM_PROMPT_MAX_LENGTH,
  type AssistantWizardValues,
} from '@/features/assistants/schemas'
import { AdminIdsInput, AdminIdsStatus } from '@/features/assistants/ui/admin-ids-input'
import { AssistantTestChat } from '@/features/assistants/ui/assistant-test-chat'
import { BotTokenField } from '@/features/assistants/ui/bot-token-field'
import { TelegramTestButton } from '@/features/assistants/ui/telegram-test-button'
import { AssistantKnowledgePanel } from '@/features/knowledge/ui/assistant-knowledge-panel'

const STEPS = [
  { id: 'basic', title: 'Основное', icon: Bot },
  { id: 'connection', title: 'Подключение', icon: KeyRound },
  { id: 'personality', title: 'Личность', icon: UserRound },
  { id: 'knowledge', title: 'База знаний', icon: BookOpen },
  { id: 'test', title: 'Тест', icon: MessageSquare },
] as const

const TONES: AssistantTone[] = ['friendly', 'formal', 'neutral', 'playful']
const LANGUAGES: AssistantLanguage[] = ['ru', 'en', 'auto']

const DEFAULT_VALUES: AssistantWizardValues = {
  name: '',
  botToken: '',
  adminIds: [],
  systemPrompt: '',
  tone: 'friendly',
  language: 'ru',
}

interface CreateAssistantWizardProps {
  workspaceId: string
  open: boolean
  onOpenChange: (open: boolean) => void
}

export function CreateAssistantWizard({
  workspaceId,
  open,
  onOpenChange,
}: CreateAssistantWizardProps) {
  const navigate = useNavigate()
  const createAssistant = useCreateAssistant(workspaceId)
  const [step, setStep] = useState(0)
  const [assistant, setAssistant] = useState<Assistant | null>(null)
  const [confirmCloseOpen, setConfirmCloseOpen] = useState(false)
  const wasOpenRef = useRef(false)
  const updateAssistant = useUpdateAssistant(workspaceId, assistant?.id ?? '')

  const form = useForm<AssistantWizardValues>({
    resolver: zodResolver(assistantWizardSchema),
    defaultValues: DEFAULT_VALUES,
  })
  const adminIds = useWatch({ control: form.control, name: 'adminIds' }) ?? []
  const systemPrompt = useWatch({ control: form.control, name: 'systemPrompt' }) ?? ''

  const resetWizard = useCallback(() => {
    form.reset(DEFAULT_VALUES)
    setStep(0)
    setAssistant(null)
    setConfirmCloseOpen(false)
  }, [form])

  useEffect(() => {
    if (open && !wasOpenRef.current) {
      resetWizard()
    }
    wasOpenRef.current = open
  }, [open, resetWizard])

  const goToStep = (nextStep: number) => {
    setStep(nextStep)
  }

  const handleCloseRequest = (nextOpen: boolean) => {
    if (nextOpen) return

    if (form.formState.isDirty) {
      setConfirmCloseOpen(true)
      return
    }

    resetWizard()
    onOpenChange(false)
  }

  const handleConfirmClose = () => {
    resetWizard()
    onOpenChange(false)
  }

  const handleNext = async () => {
    if (step === 0) {
      if (await form.trigger(['name'])) {
        goToStep(1)
      }
      return
    }

    if (step === 1) {
      if (await form.trigger(['botToken', 'adminIds'])) {
        goToStep(2)
      }
      return
    }

    if (step === 2) {
      if (!(await form.trigger(['systemPrompt', 'tone', 'language']))) {
        return
      }

      if (assistant) {
        const values = form.getValues()
        try {
          await updateAssistant.mutateAsync({
            name: values.name.trim(),
            adminIds: values.adminIds,
            systemPrompt: values.systemPrompt.trim(),
            tone: values.tone,
            language: values.language,
            ...(values.botToken.trim() ? { botToken: values.botToken.trim() } : {}),
          })
          form.reset(form.getValues())
        } catch (error) {
          toast.error('Не удалось сохранить изменения', {
            description: getErrorMessage(error),
          })
          return
        }
        goToStep(3)
        return
      }

      const values = form.getValues()
      try {
        const created = await createAssistant.mutateAsync({
          name: values.name.trim(),
          botToken: values.botToken.trim(),
          adminIds: values.adminIds,
          systemPrompt: values.systemPrompt.trim(),
          tone: values.tone,
          language: values.language,
        })
        setAssistant(created)
        form.reset(form.getValues())
        goToStep(3)
        toast.success('Ассистент создан', {
          description: 'Теперь можно загрузить базу знаний и проверить ответы',
        })
      } catch (error) {
        toast.error('Не удалось создать ассистента', {
          description: getErrorMessage(error),
        })
      }
      return
    }

    if (step === 3) {
      goToStep(4)
    }
  }

  const handleFinish = () => {
    if (!assistant) return
    const assistantId = assistant.id
    resetWizard()
    onOpenChange(false)
    navigate(`/workspaces/${workspaceId}/assistants/${assistantId}`)
  }

  const StepIcon = STEPS[step]?.icon ?? Bot
  const isCreating = createAssistant.isPending

  return (
    <>
      <Dialog open={open} onOpenChange={handleCloseRequest}>
        <DialogContent className="glass-panel max-h-[92dvh] gap-0 overflow-hidden border-white/12 p-0 sm:max-w-3xl">
          <DialogHeader className="border-b border-white/8 bg-white/[0.03] px-6 pt-6 pb-4">
            <div className="flex items-start gap-3">
              <span className="flex size-10 shrink-0 items-center justify-center rounded-2xl border border-white/12 bg-primary/15 text-primary">
                <StepIcon className="size-4" aria-hidden />
              </span>
              <div>
                <DialogTitle>Новый ассистент · {STEPS[step]?.title}</DialogTitle>
                <DialogDescription className="mt-1">
                  Шаг {step + 1} из {STEPS.length}. Настройки сохраняются по мере прохождения.
                </DialogDescription>
              </div>
            </div>
          </DialogHeader>

          <div className="border-b border-white/8 px-4 py-3 sm:px-6">
            <ol className="flex items-center gap-1">
              {STEPS.map((item, index) => {
                const isActive = index === step
                const isCompleted = index < step
                const isReachable = index < step

                return (
                  <li key={item.id} className="flex flex-1 items-center gap-1">
                    <button
                      type="button"
                      onClick={() => isReachable && index !== step && setStep(index)}
                      disabled={!isReachable}
                      aria-current={isActive ? 'step' : undefined}
                      className={cn(
                        'flex min-w-0 flex-1 items-center justify-center gap-1.5 rounded-xl px-2 py-1.5 text-xs transition-colors sm:justify-start',
                        isActive && 'bg-white/[0.07] text-foreground',
                        !isActive && isCompleted && 'text-primary/90 hover:bg-white/[0.04]',
                        !isActive && !isCompleted && 'text-muted-foreground/60',
                        isReachable && !isActive && 'cursor-pointer',
                        !isReachable && !isActive && 'cursor-not-allowed',
                      )}
                    >
                      <span
                        className={cn(
                          'flex size-6 shrink-0 items-center justify-center rounded-full border text-[11px]',
                          isActive && 'border-primary/50 bg-primary/20 text-foreground',
                          isCompleted && 'border-primary/30 bg-primary/10 text-primary',
                          !isActive && !isCompleted && 'border-white/10',
                        )}
                      >
                        {isCompleted ? <Check className="size-3" aria-hidden /> : index + 1}
                      </span>
                      <span className="hidden truncate sm:inline">{item.title}</span>
                    </button>
                    {index < STEPS.length - 1 ? (
                      <span className="h-px w-3 shrink-0 bg-white/10" aria-hidden />
                    ) : null}
                  </li>
                )
              })}
            </ol>
          </div>

          <div className="min-h-0 flex-1 overflow-y-auto px-6 py-5">
            {step === 0 ? (
              <div className="space-y-4">
                <div className="space-y-2">
                  <Label htmlFor="wizard-name">Название ассистента</Label>
                  <Input
                    id="wizard-name"
                    autoFocus
                    placeholder="Например, Поддержка магазина"
                    aria-invalid={Boolean(form.formState.errors.name)}
                    {...form.register('name')}
                  />
                  {form.formState.errors.name ? (
                    <p className="text-xs text-destructive">{form.formState.errors.name.message}</p>
                  ) : (
                    <FieldHint className="mt-0">
                      Так ассистент будет называться в панели. Имя в Telegram задаётся отдельно в
                      @BotFather.
                    </FieldHint>
                  )}
                </div>

                <div className="rounded-2xl border border-white/10 bg-white/[0.025] p-4">
                  <p className="flex items-center gap-2 text-sm font-medium text-foreground">
                    <Sparkles className="size-4 text-primary" aria-hidden />
                    Что будет дальше
                  </p>
                  <ol className="mt-2 space-y-1.5 text-xs leading-relaxed text-muted-foreground">
                    <li>1. Подключите токен бота из @BotFather.</li>
                    <li>2. Задайте промпт, тон и язык ответов.</li>
                    <li>3. Загрузите документы базы знаний.</li>
                    <li>4. Проверьте ответы в тест-чате и в Telegram.</li>
                  </ol>
                </div>
              </div>
            ) : null}

            {step === 1 ? (
              <div className="space-y-6">
                <div className="space-y-2">
                  <Label htmlFor="wizard-token">Токен бота</Label>
                  <Controller
                    control={form.control}
                    name="botToken"
                    render={({ field }) => (
                      <BotTokenField
                        id="wizard-token"
                        workspaceId={workspaceId}
                        value={field.value}
                        onChange={field.onChange}
                        invalid={Boolean(form.formState.errors.botToken)}
                      />
                    )}
                  />
                  {form.formState.errors.botToken ? (
                    <p className="text-xs text-destructive">
                      {form.formState.errors.botToken.message}
                    </p>
                  ) : (
                    <FieldHint className="mt-0">
                      Откройте @BotFather → команда /newbot → скопируйте токен. Нажмите «Проверить»,
                      чтобы убедиться, что Telegram принимает токен.
                    </FieldHint>
                  )}
                </div>

                <div className="space-y-2">
                  <Label htmlFor="wizard-admins">ID администраторов</Label>
                  <Controller
                    control={form.control}
                    name="adminIds"
                    render={({ field }) => (
                      <AdminIdsInput
                        id="wizard-admins"
                        value={field.value}
                        onChange={field.onChange}
                        invalid={Boolean(form.formState.errors.adminIds)}
                      />
                    )}
                  />
                  {form.formState.errors.adminIds ? (
                    <p className="text-xs text-destructive">
                      {form.formState.errors.adminIds.message ??
                        form.formState.errors.adminIds.root?.message}
                    </p>
                  ) : (
                    <AdminIdsStatus hasIds={adminIds.length > 0} />
                  )}
                  <FieldHint className="mt-0">
                    Свой numeric ID можно узнать у @userinfobot. Уведомления об эскалации придут
                    этим аккаунтам от имени бота.
                  </FieldHint>
                </div>
              </div>
            ) : null}

            {step === 2 ? (
              <div className="space-y-6">
                <div className="space-y-2">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <Label htmlFor="wizard-prompt">Системный промпт</Label>
                    <span className="text-xs text-muted-foreground">
                      {systemPrompt.length} / {SYSTEM_PROMPT_MAX_LENGTH}
                    </span>
                  </div>
                  <Textarea
                    id="wizard-prompt"
                    rows={6}
                    placeholder="Опишите роль, стиль и границы ответов ассистента"
                    aria-invalid={Boolean(form.formState.errors.systemPrompt)}
                    {...form.register('systemPrompt')}
                  />
                  {form.formState.errors.systemPrompt ? (
                    <p className="text-xs text-destructive">
                      {form.formState.errors.systemPrompt.message}
                    </p>
                  ) : (
                    <FieldHint className="mt-0">
                      Промпт задаёт характер и правила. Можно начать с шаблона или описать своими
                      словами.
                    </FieldHint>
                  )}

                  <div className="flex flex-wrap items-center gap-1.5">
                    <span className="text-xs text-muted-foreground">Шаблоны:</span>
                    {assistantPromptPresets.map((preset) => (
                      <Button
                        key={preset.id}
                        type="button"
                        variant="outline"
                        size="sm"
                        className="h-6 rounded-full px-2 text-[11px]"
                        onClick={() =>
                          form.setValue('systemPrompt', preset.prompt, { shouldDirty: true })
                        }
                      >
                        {preset.label}
                      </Button>
                    ))}
                  </div>
                </div>

                <div className="grid gap-4 sm:grid-cols-2">
                  <div className="space-y-2">
                    <Label htmlFor="wizard-tone">Тон общения</Label>
                    <Controller
                      control={form.control}
                      name="tone"
                      render={({ field }) => (
                        <Select value={field.value} onValueChange={field.onChange}>
                          <SelectTrigger id="wizard-tone" className="w-full">
                            <SelectValue />
                          </SelectTrigger>
                          <SelectContent>
                            {TONES.map((tone) => (
                              <SelectItem key={tone} value={tone}>
                                {assistantToneLabels[tone]}
                              </SelectItem>
                            ))}
                          </SelectContent>
                        </Select>
                      )}
                    />
                    <FieldHint className="mt-0">
                      Дружелюбный — тёплый тон, официальный — сдержанный, нейтральный —
                      универсальный, игривый — лёгкий и неформальный.
                    </FieldHint>
                  </div>

                  <div className="space-y-2">
                    <Label htmlFor="wizard-language">Язык ответов</Label>
                    <Controller
                      control={form.control}
                      name="language"
                      render={({ field }) => (
                        <Select value={field.value} onValueChange={field.onChange}>
                          <SelectTrigger id="wizard-language" className="w-full">
                            <SelectValue />
                          </SelectTrigger>
                          <SelectContent>
                            {LANGUAGES.map((language) => (
                              <SelectItem key={language} value={language}>
                                {assistantLanguageLabels[language]}
                              </SelectItem>
                            ))}
                          </SelectContent>
                        </Select>
                      )}
                    />
                    <FieldHint className="mt-0">
                      «Определять автоматически» отвечает на языке пользователя.
                    </FieldHint>
                  </div>
                </div>

                <FieldHint className="mt-0">
                  После этого шага ассистент будет создан — даже если закроете мастер, он останется
                  в проекте.
                </FieldHint>
              </div>
            ) : null}

            {step === 3 && assistant ? (
              <div className="space-y-4">
                <div>
                  <p className="text-sm font-medium text-foreground">Документы базы знаний</p>
                  <p className="mt-1 text-xs leading-relaxed text-muted-foreground">
                    Загрузите PDF, DOCX, TXT, MD, CSV или HTML до 20 МБ. Шаг можно пропустить и
                    вернуться позже из карточки ассистента.
                  </p>
                </div>
                <AssistantKnowledgePanel
                  workspaceId={workspaceId}
                  assistantId={assistant.id}
                  canManage
                  canManageExternalKnowledge
                />
              </div>
            ) : null}

            {step === 4 && assistant ? (
              <div className="space-y-5">
                <div>
                  <p className="text-sm font-medium text-foreground">Проверьте ответы</p>
                  <p className="mt-1 text-xs leading-relaxed text-muted-foreground">
                    Тест-чат работает без Telegram. Если хотите проверить доставку, отправьте
                    сообщение администраторам через бота.
                  </p>
                </div>
                <AssistantTestChat
                  workspaceId={workspaceId}
                  assistantId={assistant.id}
                  assistantName={assistant.name}
                />
                <TelegramTestButton workspaceId={workspaceId} assistantId={assistant.id} />
              </div>
            ) : null}
          </div>

          <div className="flex items-center justify-between gap-3 border-t border-white/8 bg-white/[0.02] px-6 py-4">
            <Button
              type="button"
              variant="ghost"
              onClick={() => setStep((previous) => Math.max(previous - 1, 0))}
              disabled={step === 0 || isCreating}
            >
              <ChevronLeft />
              Назад
            </Button>

            <div className="flex items-center gap-2">
              {step === 3 ? (
                <Button type="button" variant="ghost" onClick={() => goToStep(4)}>
                  Пропустить
                </Button>
              ) : null}

              {step < 4 ? (
                <Button type="button" onClick={() => void handleNext()} disabled={isCreating}>
                  {isCreating ? <Loader2 className="animate-spin" /> : null}
                  {isCreating
                    ? 'Создаём…'
                    : step === 2
                      ? assistant
                        ? 'Сохранить и продолжить'
                        : 'Создать ассистента'
                      : 'Далее'}
                  {!isCreating ? <ChevronRight /> : null}
                </Button>
              ) : (
                <Button type="button" onClick={handleFinish}>
                  Завершить
                  <Check />
                </Button>
              )}
            </div>
          </div>
        </DialogContent>
      </Dialog>

      <ConfirmDialog
        open={confirmCloseOpen}
        onOpenChange={setConfirmCloseOpen}
        title="Закрыть мастер создания?"
        description="Введённые данные не сохранены. Ассистент не будет создан, пока вы не дойдёте до шага «Личность»."
        confirmLabel="Закрыть без сохранения"
        cancelLabel="Продолжить"
        destructive
        onConfirm={handleConfirmClose}
      />
    </>
  )
}
